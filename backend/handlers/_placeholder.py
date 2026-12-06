"""Shared helper for placeholder handlers.

Logs only ids and S3 keys, never report text (docs/security.md).
"""

import json
import logging
from typing import Any

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def log_step(step: str, event: dict[str, Any]) -> None:
    safe = {k: event.get(k) for k in ("bucket", "key", "vendorId", "reportId")}
    logger.info(json.dumps({"step": step, "placeholder": True, **safe}))
