"""Year-over-year comparison by Claude (T-17, D-09, architecture section 7).

Claude compares the two structured extractions (never the PDFs or page text). Code only parses
the output into the Diff schema and resolves item references back to each year's extraction;
an unknown reference is a parse failure and fails the run. Every change is a suggestion the
analyst reviews (D-08): nothing here approves, rejects or scores a vendor.
"""

import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

PROMPT_VERSION = "compare_v1"
PROMPT_DIR = Path(__file__).resolve().parent.parent / "prompts"
MAX_TOKENS = 16000
SCALARS = (
    "vendor",
    "system_name",
    "report_type",
    "report_kind",
    "period_start",
    "period_end",
    "service_auditor",
    "opinion",
    "opinion_basis",
)


class CompareError(RuntimeError):
    """The run must fail visibly; message holds a reason code, never report text."""


class ModelChange(BaseModel):
    category: str
    change_type: Literal["added", "removed", "modified", "possible_rename"]
    title: str
    prior_item_id: str | None
    current_item_id: str | None
    explanation: str
    suggested_impact: Literal["positive", "negative", "neutral"]


class ModelDiff(BaseModel):
    changes: list[ModelChange]


def number_items(data: dict[str, Any]) -> dict[str, Any]:
    """Give each list item an item_id like "exceptions[0]" so Claude can refer to it."""
    out: dict[str, Any] = {}
    for k, v in data.items():
        if isinstance(v, list):
            out[k] = [
                {"item_id": f"{k}[{i}]", **x}
                if isinstance(x, dict)
                else {"item_id": f"{k}[{i}]", "value": x}
                for i, x in enumerate(v)
            ]
        else:
            out[k] = v
    return out


def resolve(data: dict[str, Any], item_id: str | None) -> dict[str, Any] | None:
    if item_id is None:
        return None
    m = re.fullmatch(r"([a-z_]+)\[(\d+)\]", item_id)
    if m:
        items = data.get(m.group(1))
        idx = int(m.group(2))
        if not isinstance(items, list) or idx >= len(items):
            raise CompareError("UnknownItemRef")
        item = items[idx]
        cite = item.get("cite") if isinstance(item, dict) else None
        return {
            "item_id": item_id,
            "value": item,
            "page": (cite or {}).get("page"),
            "excerpt": (cite or {}).get("excerpt"),
        }
    if item_id in SCALARS:
        cite = data.get("opinion_cite") if item_id.startswith("opinion") else None
        return {
            "item_id": item_id,
            "value": data.get(item_id),
            "page": (cite or {}).get("page"),
            "excerpt": (cite or {}).get("excerpt"),
        }
    raise CompareError("UnknownItemRef")


def compare(
    client: Any, model_id: str, report_type: str, prior: dict[str, Any], current: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    prompt = (PROMPT_DIR / f"{PROMPT_VERSION}.txt").read_text(encoding="utf-8")
    resp = client.messages.parse(
        model=model_id,
        max_tokens=MAX_TOKENS,
        system=prompt,
        messages=[
            {
                "role": "user",
                "content": f"Report type: {report_type}\n\n"
                f"<prior>\n{json.dumps(number_items(prior))}\n</prior>\n\n"
                f"<current>\n{json.dumps(number_items(current))}\n</current>",
            }
        ],
        output_format=ModelDiff,
    )
    if resp.stop_reason in ("max_tokens", "refusal"):
        raise CompareError(f"Incomplete:{resp.stop_reason}")
    parsed = resp.parsed_output
    if parsed is None:
        raise CompareError("NoParsedOutput")
    changes = []
    for c in parsed.changes:
        if c.prior_item_id is None and c.current_item_id is None:
            raise CompareError("ChangeWithoutItems")
        changes.append(
            {
                "category": c.category,
                "change_type": c.change_type,
                "title": c.title,
                "prior": resolve(prior, c.prior_item_id),
                "current": resolve(current, c.current_item_id),
                "explanation": c.explanation,
                "suggested_impact": c.suggested_impact,
                "impact_is_suggested": True,
                "analyst_decision": None,
            }
        )
    usage = getattr(resp, "usage", None)
    meta = {
        "model": model_id,
        "prompt_version": PROMPT_VERSION,
        "input_tokens": getattr(usage, "input_tokens", None),
        "output_tokens": getattr(usage, "output_tokens", None),
    }
    return changes, meta
