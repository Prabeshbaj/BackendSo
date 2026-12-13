# T-16: extract Lambda (Claude on Bedrock)

Requirements: FR-08, NFR-04, NFR-07 · Decisions: D-02, D-10, D-17, D-18, D-19, D-20 · Open items touched: O-2, O-10, O-13

## Goal
Each report's `pages.json` is turned into a validated, cited `extraction.json`, with every
citation checked in code and the model ID and prompt version recorded.

## In scope
- `soc/schemas.py` (Pydantic, architecture section 6), `prompts/extract_v1.txt`.
- `soc/extract.py`: one `messages.parse` call with `output_format=<schema>`; raises on
  `max_tokens`, `refusal`, no parsed output, or report type mismatch.
- `handlers/extract.py`: reads `pages.json`, gets the report type, runs extraction and the T-06
  citation check, writes `extraction.json`, sets the report item to `EXTRACTED`.
- `infra/deploy.sh` now bundles runtime dependencies (from `uv.lock`, arm64, py3.13) and prompts.

## Out of scope
- Per-section calls (D-17) and parallel Map state (D-21): one call per report until a synthetic
  report hits `max_tokens`. Evals (T-14) and the Sonnet vs Opus comparison (T-13, D-19).

## Open items and assumptions
- **O-2 / O-13 / D-19:** dev uses the `bedrock-runtime` client (`AnthropicBedrock`) with
  `us.anthropic.claude-sonnet-4-6` from `infra/params/dev.json` (Prabesh, 2026-12-13). Dev
  assumption, not approved. Bedrock takes API version 2026-10-21 only for Claude 4.7+, so the
  backend pins `anthropic<2` while dev uses 4.6.
- **Report type for files dropped straight into S3:** taken from object metadata
  `report-type: soc1|soc2`; missing means the run fails with `ReportTypeMissing`. The API upload
  flow will pass `reportType` instead. Confirm with Prabesh.
- Bedrock access for the account is not yet granted (Anthropic use-case form), so this is
  verified by unit tests only.

## Tests
| Test | Covers |
|---|---|
| report text only in user message inside `<report>` tags | NFR-04 |
| `max_tokens` / `refusal` / no output / type mismatch raise | NFR-07 |
| handler writes extraction with model, prompt version, citation flags; status EXTRACTED | D-10, D-18 |
| missing report type fails and writes nothing | rule 2 |

## Verification
`make check` passes. After Bedrock access: upload a synthetic SOC 2 PDF with
`--metadata report-type=soc2` and inspect `extraction.json`.
