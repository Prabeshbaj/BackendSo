"""Citation check (T-06, D-10): does each cited excerpt appear on its cited page?

Pure functions over pages.json and an extraction dict (model_dump() output). A citation is any
object with integer "page" and string "excerpt" keys, at any depth. Claude's citations are never
trusted; code checks them against the Textract text of that page.
"""

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, TypedDict

# Similarity needed for a near match (OCR noise, a dropped character). Tuned on synthetic
# fixtures only; revisit with the T-14 eval harness.
FUZZY_THRESHOLD = 0.92
MIN_EXCERPT_CHARS = 8

_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", " ": " "})


class CitationFlag(TypedDict):
    path: str
    page: int
    verified: bool
    reason: str  # "exact", "fuzzy", "page not found", "too short", "not found on page"


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_QUOTES)
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)  # join hyphenated line breaks
    text = text.replace("|", " ")  # table cell separators from pages.json
    return re.sub(r"\s+", " ", text).strip().lower()


def page_texts(pages: list[dict[str, Any]]) -> dict[int, str]:
    out: dict[int, str] = {}
    for p in pages:
        parts = [str(p.get("text", ""))] + [str(t) for t in p.get("tables", [])]
        out[int(p["page"])] = normalise("\n".join(parts))
    return out


def _best_window_ratio(needle: str, hay: str) -> float:
    """Best similarity of needle against word-aligned windows of the same length in hay."""
    n = len(needle)
    if n == 0 or len(hay) < n * 0.8:
        return SequenceMatcher(None, needle, hay).ratio() if hay else 0.0
    starts = [0] + [m.end() for m in re.finditer(r" ", hay)]
    best = 0.0
    first = needle.split(" ", 1)[0]
    for s in starts:
        window = hay[s : s + n + 5]
        # Cheap filter: skip windows that share nothing with the excerpt's first word.
        if first[:3] not in window[: len(first) + 10]:
            continue
        sm = SequenceMatcher(None, needle, window)
        if sm.quick_ratio() <= best:
            continue
        best = max(best, sm.ratio())
        if best >= 0.999:
            break
    return best


def verify_excerpt(excerpt: str, page_text: str) -> tuple[bool, str]:
    needle = normalise(excerpt)
    if len(needle) < MIN_EXCERPT_CHARS:
        return False, "too short"
    if needle in page_text:
        return True, "exact"
    if _best_window_ratio(needle, page_text) >= FUZZY_THRESHOLD:
        return True, "fuzzy"
    return False, "not found on page"


def _walk(node: Any, path: str) -> list[tuple[str, dict[str, Any]]]:
    found: list[tuple[str, dict[str, Any]]] = []
    if isinstance(node, dict):
        if isinstance(node.get("page"), int) and isinstance(node.get("excerpt"), str):
            found.append((path, node))
        for k, v in node.items():
            found.extend(_walk(v, f"{path}.{k}" if path else str(k)))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            found.extend(_walk(v, f"{path}[{i}]"))
    return found


def verify_citations(extraction: dict[str, Any], pages: list[dict[str, Any]]) -> list[CitationFlag]:
    texts = page_texts(pages)
    flags: list[CitationFlag] = []
    for path, cite in _walk(extraction, ""):
        page = int(cite["page"])
        if page not in texts:
            flags.append(
                {"path": path, "page": page, "verified": False, "reason": "page not found"}
            )
            continue
        ok, reason = verify_excerpt(cite["excerpt"], texts[page])
        flags.append({"path": path, "page": page, "verified": ok, "reason": reason})
    return flags
