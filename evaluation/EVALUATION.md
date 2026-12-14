# PolOCRBench: evaluation rules

Every rule below is implemented in the scoring code and covered by tests (`test_ocen_zgloszenie.py`,
`test_polocr_eval.py`, `test_teds.py`, `test_kie_score.py`, `test_normalize_pl.py`). Evaluation is automatic and
deterministic, without model-based judges. License: Apache-2.0.

## Data layout (release)

```
data/<split>/images/<page_id>.{png,jpg}
data/<split>/metadata.jsonl      one line per page: page_id, subtasks (A / B / C), doc_type, ...
data/<split>/<batch>/            optional further batches (images/ + metadata.jsonl, file_name relative to the batch)
data/<split>/**/forms/           form template dictionaries <form_code>.fields.json (field ids and types)
refs/<split>/<page_id>.json      {"md": ..., "tables_html": [...], "kie": {...}} for the subtasks of the page
schemas/                         KIE JSON schemas (invoice, contract, official_letter, form, common)
```

The public repository holds this layout without `refs/`: the references of Test A and Test B are kept by the
organizers.

All `metadata.jsonl` files under `data/<split>/` together form the split; a `page_id` appears in exactly one of them.
A page can belong to more than one subtask (for example a page with a table is scored in A and in B).

## Submission format

A submission is a directory with up to three files, one per subtask:

```
out_A.tsv   page_id<TAB>JSON string with the page transcription in Markdown
out_B.tsv   page_id<TAB>JSON string with HTML containing one or more <table> elements
out_C.tsv   page_id<TAB>JSON object following the schema of the document type, including doc_type
```

1. Lines are matched by `page_id`; their order does not matter. Newlines inside values are escaped by JSON (`\n`).
2. A missing file means the subtask is not entered.
3. A page missing from an entered subtask's file is scored as empty output (A: CER 1 for that page; B: TEDS 0;
   C: no fields). A value that is not a JSON string (A, B) counts as empty output; invalid JSON in C counts as no
   output.
4. A `page_id` that does not belong to the subtask is an error (the whole file is rejected).
5. Size limits, applied before scoring: an `out_X.tsv` file larger than 50 MB is rejected (the subtask counts as not
   entered); a page whose JSON value is longer than 4 × the longest reference of the subtask (at least 4000
   characters) or has more than 4 × the most lines of any reference (at least 200) is scored as empty output. Every
   rejection is listed with its reason in the `odrzucone` field of the result.
6. The aggregate is reported twice: the mean over entered subtasks (`srednia_zgloszonych`, flag `czesciowe` when a
   subtask is missing) and the mean with missing subtasks counted as 0 (`srednia_braki_jako_0`). The ranking rule
   picks one of the two fields; the script does not decide it.

## Metrics

| subtask | primary score (higher is better) | definition |
|---|---|---|
| A | 1 − CER | corpus CER = Σ Levenshtein(output, reference) / Σ reference characters, clipped to [0, 1] |
| B | TEDS | tree-edit-distance similarity of HTML tables (APTED), mean over pages; several tables on a page are matched one-to-one to maximise total TEDS, so table order does not matter |
| C | F1 | micro F1 over schema fields (TP / FP / FN summed over pages) |

Aggregate: mean of 1 − CER, TEDS and F1 over subtasks (rule 6). Every score has a 95 % bootstrap confidence interval
over pages (1000 draws, fixed seed).

### Normalization

- **A (text):** markup is removed from output and reference alike before CER: Markdown heading marks, bullet marks
  (`-`, `*`, `+`, `•`), emphasis (`**`, `__`, backticks), table pipes and separators, HTML tags and comments (cells
  become spaces, blocks become line breaks; a tag is `<name ...>` with an ASCII name, so printed `<https://...>`,
  `<name@domain>` stay as text); printed numbers and labels (`1.`, `1)`, `§ 5.`) stay. Then Unicode NFC;
  typographic quotes („ ” “ « » ‚ ’ ‘) mapped to `"` / `'`; en / em dashes and minus signs mapped to `-`; runs of
  spaces, tabs and non-breaking spaces collapsed to one space; lines trimmed; for the primary CER every run of
  whitespace, line breaks included, counts as one space (line and paragraph breaks are scored by the structure score;
  CER with line breaks kept is reported as auxiliary `cer_plain_line_breaks`). LaTeX math (`$...$`, `$$...$$`):
  whitespace, `\left`, `\right`, `\displaystyle` and spacing commands removed, `^{x}` / `_{x}` with one character
  written as `^x` / `_x`; other notation differences count as errors. Structure is scored only by the structure
  score below, so markup is not penalised twice. CER on the full output with markup is reported as auxiliary.
  Masked personal data (rectangles drawn over the page) has no text in the reference: transcribe the visible text
  around it and write nothing for the mask (no placeholder such as `[zamaskowane]`, which would count as extra
  characters).
- **A, auxiliary:** WER on the same normalized text; Markdown structure score = 1 − edit distance between the
  sequences of block types (headings h1–h6, paragraphs, bullet items, numbered items, tables, code), normalized by
  the longer sequence. Content is not part of the structure score. Annotation conventions: `data/README.md`.
- **B:** cell text normalized as in A; `thead`, `tbody`, `tfoot` removed; colspan and rowspan compared exactly;
  TEDS-struct (structure only) reported as auxiliary. Unparsable HTML scores 0.
- **C:** each leaf field has a type in the schema (`x-field-type`), for a form in the template dictionary of its
  `form_code`, and is compared after type-specific normalization:
  dates to `YYYY-MM-DD` (numeric, Roman-numeral and Polish month names), amounts to a decimal number with two places
  (spaces, `zł`, comma decimals handled), NIP and PESEL to digits, postal codes, IBAN, KRS, VAT rates, currencies,
  names (legal forms such as `sp. z o.o.`) and addresses (street prefixes) to a canonical form. Arrays are matched by
  key (e.g. invoice line number), by order or as sets, as declared in the schema (`x-match`). A wrong `doc_type`
  makes all reference fields false negatives. Text, name and legal-reference values longer than 40 characters after
  normalization count as correct when the normalized edit distance is at most 0.1 and the digits in both strings
  are identical; elements of sets (e.g. the legal bases of a letter) without an exact match are paired one-to-one
  under the same rule (Hungarian matching), so their order does not matter. Amounts in words and all other field
  types are always compared exactly. Results are also reported per field type, and as two auxiliary columns: F1 of
  identifier fields (PESEL, NIP, REGON, KRS, IBAN, EU VAT number) and F1 of all other fields.
  Identifiers in the documents are synthetic, taken from unassigned number ranges (for example a PESEL with month
  code 13–20, a NIP with tax-office code 000), so they may fail real-world validation on purpose: transcribe them
  exactly as printed and do not correct or validate them. The primary C score stays F1 over all fields.
- **C, names:** names of authorities, companies and parties are stored in the nominative case; when the page prints
  a different form (e.g. the genitive in the instructions on appeal), that printed form is also accepted. References
  list such forms in a `_warianty` object (`{"value in the reference": ["form printed on the page", ...]}`), which is
  not part of the output schema; predictions never need it. Addresses are synthetic and postal codes do not
  necessarily match localities, so do not validate them.
- **C, `deadline`:** the time limit for an action of the addressee stated in a summons or in the instructions on
  appeal (e.g. appeal, payment demanded in a summons, completion of documents), in the form printed (days + action,
  or a date); a payment date in the operative part of a decision belongs only to `decision_operative_part`.

## Running

```
pip install --require-hashes -r requirements-lock.txt
python ocen_zgloszenie.py --wydanie RELEASE_DIR --split test_a --zgloszenie SUBMISSION_DIR --schema RELEASE_DIR/schemas
```

## AmuEval layout (export)

The release above is the single source. For the AmuEval platform the same data are exported deterministically
(`eksport_amueval.py eksport`): `in.tsv` with one line per (page, subtask) (`PageId`, `Subtask`, `DocType`,
`Image`), `in-header.tsv`, `out-header.tsv`, and `expected.tsv` (one JSON value per line) only with an explicit
`--z-expected`, which is refused for Test B splits. A line-aligned `out.tsv`
is converted back to `out_A.tsv` / `out_B.tsv` / `out_C.tsv` (`eksport_amueval.py powrot`) and scored by the same
script, so both routes give identical numbers (tested). `out.tsv` must have as many lines as `in.tsv`; an empty line
or `null` means no output for that page. The platform's `config.txt` is agreed with AmuEval before the release.
