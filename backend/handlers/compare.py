"""compare step (placeholder until T-17).

Real version finds the prior report (same vendor, type and system, D-24), asks Claude to
compare the two extractions, validates the diff in code (D-09) and writes diff.json.
"""

from typing import Any

from handlers._placeholder import log_step


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    log_step("compare", event)
    return {"status": "PLACEHOLDER", "placeholder": True}
