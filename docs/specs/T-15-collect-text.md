# T-15: collect_text Lambda (with T-05 Textract to pages.json)

Requirements: FR-07 (read whole report) · Decisions: D-05, D-14, D-21 · Open items touched: none

## Goal
After the async Textract job succeeds, the pipeline writes `pages.json` next to the PDF so the
extract step can read every page, and the citation check has independent page text (D-10).

## In scope
- `backend/soc/textract.py`: pure `blocks_to_pages` and `render_table` (T-05).
- `backend/handlers/collect_text.py`: pages through `GetDocumentAnalysis` (`NextToken`, 1000 per
  call), writes `vendors/<vendorId>/<year>/<reportId>/pages.json`, returns `{pagesKey}`.
- Fails visibly (raises) if the job is not `SUCCEEDED` or produced no text.

## Out of scope
- Extraction, citations, comparison (T-06, T-16, T-17). No template or state machine change.

## Open items and assumptions
- Merged table cells are rendered in their top-left position only. Acceptable for the MVP;
  revisit with the T-12 Textract spike on synthetic scanned PDFs.

## Files and interfaces
- Output shape: `[{"page": 1, "text": "...", "tables": ["a | b | c\nd | e | f"]}]`.
- A `|` inside a cell is replaced with `/` so rows stay parseable.

## Tests
| Test | Covers |
|---|---|
| `test_textract.py`: page numbers, line order, 2x3 table, pipe escape | T-05 |
| `test_collect_text.py`: Stubber with two `NextToken` pages + moto S3; idempotent rerun; FAILED and empty raise | T-15 |

## Verification
`make check` passes. After deploy, a synthetic PDF upload produces `pages.json` beside it.
