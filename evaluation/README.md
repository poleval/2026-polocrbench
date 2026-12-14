# PolOCRBench scorer

Scoring code for the PolOCRBench Polish OCR benchmark (subtasks A: page text, B: tables, C: key-information
extraction). Evaluation is automatic and deterministic. The full evaluation rules (data layout, submission format,
size limits, metrics, normalization) are in `EVALUATION.md`.

License: MIT (see `LICENSE`). `teds.py` contains code derived from PubTabNet `src/metric.py` (Copyright 2020 IBM),
which is licensed under the Apache License 2.0 (see `LICENSE-APACHE-2.0`); those parts remain under Apache-2.0.

## Contents

| file | role |
|---|---|
| `ocen_zgloszenie.py` | scores a whole submission (`out_A.tsv` / `out_B.tsv` / `out_C.tsv`) on a release split; aggregate result |
| `polocr_eval.py` | scores a single subtask from an `expected.tsv` / `out.tsv` pair, with 95 % bootstrap confidence intervals |
| `polocr_agregat.py` | aggregate over subtasks (mean of 1 − CER, TEDS, F1) |
| `eksport_amueval.py` | export of a release split to the AmuEval layout and conversion of an AmuEval `out.tsv` back to a submission |
| `cer_ext.py`, `md_struct.py`, `normalize_pl.py`, `teds.py`, `kie_score.py` | metrics and normalization rules |
| `test_*.py` | tests (`pytest`) |
| `kie/examples/` | fictitious example documents and a form template dictionary used by the tests |

## Environment

Python 3.10 or 3.11. Runtime dependencies are pinned with hashes of every PyPI file of the pinned version:

```
python -m venv venv
venv/bin/python -m pip install --require-hashes -r requirements-lock.txt     # Windows: venv\Scripts\python.exe
venv/bin/python -m pip install pytest                                         # tests only
venv/bin/python -m pytest -q                                                  # in this directory
```

`requirements-lock.txt` pins apted 1.0.3, lxml 6.1.2, numpy 2.2.6, rapidfuzz 3.14.5, scipy 1.15.3
(`requirements.txt` lists the same packages unpinned by hash). The KIE JSON schemas (invoice, contract,
official_letter, form, common) are the repository's [`schemas/`](../schemas/); the tests use them from there.

## Scoring a whole submission

```
python ocen_zgloszenie.py --wydanie RELEASE_DIR --split test_a --zgloszenie SUBMISSION_DIR --schema RELEASE_DIR/schemas
```

Release layout: `data/<split>/metadata.jsonl` (page_id, subtasks, doc_type, …; optional batch subdirectories with their
own `metadata.jsonl`, such as `data/test_b/p01/`), form template dictionaries in
`data/<split>/**/forms/<form_code>.fields.json`, and `refs/<split>/<page_id>.json` =
`{"md": …, "tables_html": [...], "kie": {...}}`. This repository is such a release without `refs/`: the references
of Test A and Test B are kept by the organizers.
Submission: a directory with `out_A.tsv` / `out_B.tsv` / `out_C.tsv`, one line per page `page_id<TAB>JSON value`
(A: Markdown string, B: HTML string, C: KIE object). A missing file means the subtask is not entered; a missing page
is empty output; a `page_id` outside the subtask is an error (exit code 2). Output: JSON on stdout with per-subtask
results (as `polocr_eval.py`) and the aggregate (`srednia_zgloszonych`, `srednia_braki_jako_0`, `czesciowe`), plus
rejected files / pages with reasons in `odrzucone`.

## Scoring a single subtask

```
python polocr_eval.py --subtask A --expected expected.tsv --out out.tsv [--manifest layers.tsv] [--bloki blocks.tsv]
python polocr_eval.py --subtask B --expected expected_html.tsv --out out.tsv
python polocr_eval.py --subtask C --expected expected.tsv --out out.tsv --schema SCHEMA_DIR [--forms FORMS_DIR]
```

Input: two TSV files without header, one row per page: `page_id<TAB>JSON value`, UTF-8, joined by `page_id`
(row order does not matter).

| subtask | value in `expected.tsv` and `out.tsv` |
|---|---|
| A | JSON string: page text (Markdown or plain text) |
| B | JSON string: HTML with one or more `<table>` |
| C | JSON object: KIE document with `doc_type`, validated against the schema directory given by `--schema`; the fields of a form are typed by the template dictionary of its `form_code` (`--forms`) |

A page missing from `out.tsv`, or with a non-string value in A / B, counts as empty output.
A `page_id` in `out.tsv` that is not in `expected.tsv` is an error (exit code 2).

`--manifest`: `page_id<TAB>layer`, must cover exactly the pages of `expected.tsv`; adds per-layer results.
`--bloki`: `page_id<TAB>block`; the bootstrap resamples blocks (for example documents) instead of pages.

Output: JSON on stdout (sorted keys, 6 decimal places) with a provenance header (SHA-256 of the modules, of
`expected`, `out` and the manifest, dependency versions).

## AmuEval export and return

```
python eksport_amueval.py eksport --wydanie RELEASE_DIR --split test_a --cel TARGET_DIR [--z-expected]
python eksport_amueval.py powrot --in in.tsv --out out.tsv --zgloszenie SUBMISSION_DIR
```

`eksport` writes, deterministically, `in.tsv` (one line per (page, subtask) in `metadata.jsonl` order, subtasks of a
page in order A, B, C; columns `PageId`, `Subtask`, `DocType`, `Image`), `in-header.tsv`, `out-header.tsv`,
`SHA256SUMS`, and `expected.tsv` (one JSON value per line, as in `ocen_zgloszenie.py`: A md, B tables joined with
`\n`, C kie) only with an explicit `--z-expected`, which is always refused for Test B splits.
`powrot` converts a line-aligned `out.tsv` back to `out_A.tsv` / `out_B.tsv` / `out_C.tsv`; it must have as many lines
as `in.tsv` (otherwise exit code 2); an empty line or `null` means no output for that page. The resulting submission
is scored by `ocen_zgloszenie.py`, so both routes give identical numbers (covered by a test).

## Metrics

| subtask | main score (higher is better) | definition |
|---|---|---|
| A | 1 − CER | corpus CER = Σ Levenshtein(hyp, ref) / Σ len(ref), clipped to [0, 1], on text with Markdown / HTML / DocTags markup removed symmetrically (`cer_ext.plain_text`; a tag is `<name …>` with an ASCII name, printed `<https://…>` stays; LaTeX spacing normalized), then `norm_text`: Unicode NFC, typographic quotes and dashes mapped to ASCII; every run of whitespace, line breaks included, counts as one space (`cer_ext.score_text`). Structure (line and paragraph breaks, headings, lists) is scored by `aux.md_struct`; CER with markup is `ext.cer_full_markup`, CER with line breaks kept is `ext.cer_plain_line_breaks`. |
| B | TEDS | mean over pages of tree-edit-distance similarity of HTML tables (APTED); several tables on a page are matched one-to-one; `aux.teds_struct` = structure only |
| C | F1 | micro F1 over fields (TP / FP / FN summed over pages), matching rule per field type from the schema |

Every score has a 95 % bootstrap confidence interval over pages (1000 draws, fixed seed).

Subtask A also reports metrics in `ext` (lower is better, each with a CI from the same bootstrap draws), computed on
text with markup stripped (`plain_text`): `cer_plain` (equal to the main CER), `cer_plain_line_breaks` (line breaks
kept), `cer_full_markup` (CER of the full output including markup),
CER on Polish diacritics (ą ć ę ł ń ó ś ź ż), false diacritics, CER of matched lines, unmatched reference / output
characters, order-free CER, lines split / joined by the model, pages with output longer than twice the reference,
and, separately, CER on flattened text for real PDF pages (`cer_flat_pdf`, `flat_text`: ligatures expanded,
line-break hyphenation joined, all whitespace collapsed to one space). Definitions: header of `cer_ext.py`.
