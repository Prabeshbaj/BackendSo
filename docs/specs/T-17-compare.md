# T-17: compare Lambda (prior report lookup + Claude diff)

Requirements: FR-10, FR-11 · Decisions: D-08, D-09, D-18, D-24 · Open items touched: O-2, O-8

## Goal
When a report has a prior report for the same vendor, report type and system, `diff.json` lists
every change Claude finds between the two extractions, each marked as a suggestion for the
analyst to review.

## In scope
- `handlers/extract.py` now writes registry fields: `extractionKey`, `systemName`, `periodEnd`,
  and sparse GSI2 keys (`VENDOR#<id>#<type>#<normalised system>`, `periodEnd`).
- `handlers/compare.py`: GSI2 query, descending, `GSI2SK < current periodEnd`, `Limit 1` (D-24).
  No prior, or no stated period end: `NO_PRIOR`.
- `soc/compare.py` + `prompts/compare_v1.txt`: one `messages.parse` call over both extractions
  (no report text, D-09). Code only parses into the schema and resolves `item_id` references back
  to each year's item (page and excerpt come from the extraction, not from Claude). An unknown
  reference, cut-off or refusal fails the run.
- Every change has `impact_is_suggested: true` and `analyst_decision: null` (D-08).

## Out of scope
- Excel output (T-10), API routes, analyst edits.

## Open items and assumptions
- Follows D-09 as decided ("Claude compares, code only parses"). `CLAUDE.md` rule 5 still says
  "computed in code"; PRs #2 and #3 update it.
- O-8 (how SharePoint identifies the prior report) is answered here by metadata only: vendor id
  from the S3 key, system name and period from the extraction.

## Tests
| Test | Covers |
|---|---|
| item ids, references resolved with page, suggested flag | D-08, D-09 |
| unknown reference / cut-off / refusal fail | NFR-07 |
| other vendor or other system never chosen; latest prior chosen | D-24 |

## Verification
`make check` passes. End to end after Bedrock access: upload a synthetic 2024 then 2025 report for
one vendor; the second run ends `READY_FOR_REVIEW`.
