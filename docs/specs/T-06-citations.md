# T-06: citation check in code

Requirements: FR-08 (cited findings) · Decisions: D-10 · Open items touched: none

## Goal
Every page + excerpt Claude cites is checked against the Textract text of that page, so a
finding whose excerpt can't be found is shown as "citation not verified".

## In scope
- `backend/soc/citations.py`: `verify_excerpt`, `verify_citations(extraction_dict, pages)`.
- Normalisation: NFKC, curly quotes and dashes, hyphenated line breaks joined, whitespace
  collapsed, case folded, table pipes ignored. Table text counts as page text.
- Exact substring first; otherwise best word-aligned window similarity >= 0.92 ("fuzzy").
- Excerpts under 8 normalised characters are not verified ("too short").

## Out of scope
- Calling Bedrock (T-16). Threshold tuning on real data (waits for O-4); T-14 evals revisit it.

## Tests
| Test | Covers |
|---|---|
| exact, whitespace/case, hyphen break, curly quote, table text, OCR noise | D-10 |
| invented text, wrong page, missing page, too short, null cite | D-10 |

## Verification
`make check` passes.
