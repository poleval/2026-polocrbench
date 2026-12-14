# PolOCRBench: Zero-shot / API track, rules and example prompts

## Required

- No fine-tuning and no training on PolOCRBench data. Off-the-shelf weights and APIs are allowed.
- Any prompt may be used: your own or an example prompt below. The submission gives its full text, separately for each subtask (A, B, C). A submission may cover one, two or all three subtasks, each with its own model.
- One prompt per subtask, the same for all pages. In subtask C the prompt may include page variables: the `doc_type` and the matching schema or form dictionary.
- The output comes from a single model: no separate OCR system and no second model in the loop. The answer may only be extracted mechanically (removing a ```` ```markdown ````, ```` ```html ```` or ```` ```json ```` wrapper, taking the first JSON object); its content must not be corrected.
- For each subtask, the submission gives the model name and version.

## Recommended, so that results are comparable (describe any deviation in the submission)

1. The input is one page image and the prompt, without examples (zero-shot). One call per page, no voting over several answers.
2. The image may be rescaled or converted (for example PNG to JPEG) to fit the model's limits.
3. Decoding: temperature 0, or the lowest available.
4. For an API model, give the date of the calls. Report the decoding settings and, if known, the cost per page.
5. Repeat a call only after a technical error (timeout, HTTP 429/5xx, an empty answer caused by a limit), not after a wrong answer.
6. Report the output length limit (`max_tokens`). Submit a truncated answer as it is, without completing it with another call.

## Example prompts (may be used verbatim)

### Prompt A (full page to Markdown)

```
Transcribe this document page into Markdown. Write only text that is visible on the page, character for character, in its original language and spelling; do not correct, modernise or translate anything. Keep the reading order: top to bottom, multi-column pages column by column, left to right. Use Markdown headings (#, ##, …) only for lines that are visually separated titles or section labels. Keep printed list markers as printed (1., 1), a)); write printed bullets as "- ". Do not use bold or italic. Join lines of a paragraph into one line, separate paragraphs with a blank line, and join words hyphenated at a line end. Write tables as HTML (<table>, <tr>, <td>, with colspan/rowspan). Write mathematical expressions in LaTeX ($...$ inline, $$...$$ on its own line). Leave out text that is illegible or masked, without any marker. Output only the transcription.
```

### Prompt B (tables to HTML)

```
Extract every table on this document page as HTML. Use <table>, <tr>, <th> or <td> for cells, and colspan/rowspan for merged cells, so that the structure matches the printed table. Copy the text of each cell exactly as printed, without correcting it. Output only the HTML of the tables, one <table> element per table, in reading order, and nothing else.
```

### Prompt C (fields to JSON)

```
Extract the key information from this document page as one JSON object that follows the schema below exactly: the same keys and nesting, no extra keys. Copy values exactly as printed (identifiers such as PESEL, NIP or postal codes too, even if they look invalid). Use null for a field that is empty or absent on the page. Dates as YYYY-MM-DD. Checkboxes are JSON true/false. For forms: form_code is the template code printed on the form; the keys of "fields" and "checkboxes" are the ids from the template dictionary, never the printed labels; every checkbox of the dictionary is listed, an unchecked one as false. Output only the JSON object.
Document type: {doc_type}
Schema: {schema}
```

`{doc_type}` is the page's `doc_type` from `metadata.jsonl`. `{schema}` is:

- for an invoice, contract or official letter: the schema of that type, [`schemas/<doc_type>.schema.json`](schemas/), together with [`schemas/common.schema.json`](schemas/common.schema.json), which holds the definitions it refers to (`$ref`);
- for a form: [`schemas/form.schema.json`](schemas/form.schema.json) and [`schemas/common.schema.json`](schemas/common.schema.json), together with the template dictionary of the form; for Test B: `data/test_b/p12/forms/<form_code>.fields.json`.

If the `form_code` is not known before the call, `{schema}` may hold the dictionaries of all templates of the split.

The schemas give the keys and nesting and the closed lists of the label fields (`enum`); their descriptions give the canonical form of the reference values. The scorer normalizes values by field type, so a printed form of an identifier, amount or VAT rate (for example the NIP `000-288-04-07` instead of `0002880407`) is scored the same. In label fields (`x-field-type` `enum`, such as `contract_type`), a value outside the list counts as wrong.

For forms, see also [`data/test_b/INSTRUKCJA_C_FORMULARZ.md`](data/test_b/INSTRUKCJA_C_FORMULARZ.md) (in Polish) and the format checker `data/test_b/sprawdz_out_c.py`.
