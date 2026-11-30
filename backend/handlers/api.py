"""API Lambda (placeholder until T-20). Routes and Excel generation live here.

API Gateway's JWT authorizer has already validated the Okta token; role checks are done here
from the claims (docs/security.md).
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
