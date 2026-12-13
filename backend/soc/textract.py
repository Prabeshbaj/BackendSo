"""Textract blocks -> pages.json (T-05, architecture section 4, D-14).

Pure functions: no boto3 calls here. The collect_text handler fetches every page of
GetDocumentAnalysis results and passes the blocks in.

Output shape, one item per page that has text or tables:
    {"page": 1, "text": "line 1\\nline 2", "tables": ["a | b | c\\nd | e | f"]}
"""

from collections.abc import Iterable
from typing import Any, TypedDict

Block = dict[str, Any]


class Page(TypedDict):
    page: int
    text: str
    tables: list[str]


def _child_ids(block: Block) -> list[str]:
    ids: list[str] = []
    for rel in block.get("Relationships", []) or []:
        if rel.get("Type") == "CHILD":
            ids.extend(rel.get("Ids", []))
    return ids


def _cell_text(cell: Block, by_id: dict[str, Block]) -> str:
    words: list[str] = []
    for cid in _child_ids(cell):
        child = by_id.get(cid)
        if child is None:
            continue
        if child.get("BlockType") == "WORD":
            words.append(str(child.get("Text", "")))
        elif child.get("BlockType") == "SELECTION_ELEMENT":
            words.append("[x]" if child.get("SelectionStatus") == "SELECTED" else "[ ]")
    # A pipe inside a cell would break the row format, so escape it.
    return " ".join(words).replace("|", "/")


def render_table(table: Block, by_id: dict[str, Block]) -> str:
    """Render a TABLE block as pipe-separated rows, one row per line."""
    grid: dict[int, dict[int, str]] = {}
    for cid in _child_ids(table):
        cell = by_id.get(cid)
        if cell is None or cell.get("BlockType") != "CELL":
            continue
        row, col = int(cell["RowIndex"]), int(cell["ColumnIndex"])
        grid.setdefault(row, {})[col] = _cell_text(cell, by_id)
    if not grid:
        return ""
    ncols = max(max(cols) for cols in grid.values())
    lines = []
    for row in sorted(grid):
        cells = [grid[row].get(c, "") for c in range(1, ncols + 1)]
        lines.append(" | ".join(cells))
    return "\n".join(lines)


def blocks_to_pages(blocks: Iterable[Block]) -> list[Page]:
    """Group LINE text and rendered TABLEs by page, keeping Textract's reading order."""
    block_list = list(blocks)
    by_id = {str(b["Id"]): b for b in block_list if "Id" in b}
    lines: dict[int, list[str]] = {}
    tables: dict[int, list[str]] = {}
    for b in block_list:
        kind = b.get("BlockType")
        page = int(b.get("Page", 1))
        if kind == "LINE":
            lines.setdefault(page, []).append(str(b.get("Text", "")))
        elif kind == "TABLE":
            rendered = render_table(b, by_id)
            if rendered:
                tables.setdefault(page, []).append(rendered)
    return [
        {"page": p, "text": "\n".join(lines.get(p, [])), "tables": tables.get(p, [])}
        for p in sorted(set(lines) | set(tables))
    ]
