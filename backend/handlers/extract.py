"""extract step (placeholder until T-16).

Real version sends pages.json text to Claude on Bedrock (MODEL_ID env var, never hard-coded)
and writes extraction.json.
"""

from typing import Any

from handlers._placeholder import log_step


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    log_step("extract", event)
    return {"extractionKey": None, "placeholder": True}
