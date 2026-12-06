"""collect_text step (placeholder until T-15).

Real version pages through GetDocumentAnalysis and writes pages.json next to the PDF.
"""

from typing import Any

from handlers._placeholder import log_step


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    log_step("collect_text", event)
    return {"pagesKey": None, "placeholder": True}
