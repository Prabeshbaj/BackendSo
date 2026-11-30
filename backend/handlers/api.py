"""API Lambda (placeholder until T-20). Routes and Excel generation live here.

Dev has no authorizer yet (Prabesh, 2026-11-30); Okta claims and role checks come later
(D-05a, docs/security.md).
"""

import json
from typing import Any


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    return {
        "statusCode": 501,
        "headers": {"content-type": "application/json"},
        "body": json.dumps({"error": "not implemented", "sub": claims.get("sub")}),
    }
