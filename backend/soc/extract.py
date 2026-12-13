"""Extraction with Claude on Bedrock (T-16, architecture section 6, D-17/D-18/D-20).

The report text is untrusted data: it goes in the user message inside <report> tags, never in
the system prompt (backend rule 3). Model ID and prompt version are passed in from config and
recorded with the result (D-18).
"""

from pathlib import Path
from typing import Any

from soc.schemas import SCHEMAS, BaseExtraction

PROMPT_VERSION = "extract_v1"
PROMPT_DIR = Path(__file__).resolve().parent.parent / "prompts"
# 16k keeps a non-streaming call under the SDK timeout. A report whose extraction needs more
# fails visibly on max_tokens (never stored partial); then split by section (D-17).
MAX_TOKENS = 16000


class ExtractionError(RuntimeError):
    """The run must fail visibly; message holds a reason code, never report text."""


def load_prompt(version: str = PROMPT_VERSION) -> str:
    return (PROMPT_DIR / f"{version}.txt").read_text(encoding="utf-8")


def render_report(pages: list[dict[str, Any]]) -> str:
    parts = []
    for p in pages:
        body = str(p.get("text", ""))
        tables = "\n\n".join(str(t) for t in p.get("tables", []))
        parts.append(f"=== Page {p['page']} ===\n{body}" + (f"\n\n{tables}" if tables else ""))
    return "\n\n".join(parts)


def extract(
    client: Any, model_id: str, report_type: str, pages: list[dict[str, Any]]
) -> tuple[BaseExtraction, dict[str, Any]]:
    """Returns the validated extraction and run metadata. Raises ExtractionError."""
    schema = SCHEMAS.get(report_type)
    if schema is None:
        raise ExtractionError(f"UnsupportedReportType:{report_type}")
    resp = client.messages.parse(
        model=model_id,
        max_tokens=MAX_TOKENS,
        system=load_prompt(),
        messages=[
            {
                "role": "user",
                "content": f"<report>\n{render_report(pages)}\n</report>\n\n"
                f"This is a {report_type} report. Extract it into the schema.",
            }
        ],
        output_format=schema,
    )
    if resp.stop_reason in ("max_tokens", "refusal"):
        raise ExtractionError(f"Incomplete:{resp.stop_reason}")
    parsed = resp.parsed_output
    if parsed is None:
        raise ExtractionError("NoParsedOutput")
    if parsed.report_type != report_type:
        # Architecture section 6: a mismatch stops the run for the analyst to fix.
        raise ExtractionError("ReportTypeMismatch")
    usage = getattr(resp, "usage", None)
    meta = {
        "model": model_id,
        "prompt_version": PROMPT_VERSION,
        "stop_reason": resp.stop_reason,
        "input_tokens": getattr(usage, "input_tokens", None),
        "output_tokens": getattr(usage, "output_tokens", None),
    }
    return parsed, meta
