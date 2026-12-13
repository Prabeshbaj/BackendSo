import json
from pathlib import Path

from soc.textract import blocks_to_pages, render_table

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "textract_two_pages.json").read_text())
BLOCKS = [b for r in FIXTURE["responses"] for b in r["Blocks"]]


def test_pages_numbered_and_lines_in_order() -> None:
    pages = blocks_to_pages(BLOCKS)
    assert [p["page"] for p in pages] == [1, 2]
    assert (
        pages[0]["text"] == "Independent Service Auditor's Report\nExample Vendor Inc. (synthetic)"
    )
    assert pages[1]["text"] == "No exceptions noted."
    assert pages[1]["tables"] == []


def test_two_by_three_table_rendered_as_pipe_rows() -> None:
    pages = blocks_to_pages(BLOCKS)
    assert pages[0]["tables"] == ["Control | Test | Result\nCC6.1 | Inspected logs | "]


def test_pipe_in_cell_is_escaped_and_missing_cells_padded() -> None:
    by_id = {
        "c": {
            "Id": "c",
            "BlockType": "CELL",
            "RowIndex": 1,
            "ColumnIndex": 2,
            "Relationships": [{"Type": "CHILD", "Ids": ["w"]}],
        },
        "w": {"Id": "w", "BlockType": "WORD", "Text": "a|b"},
    }
    table = {"Id": "t", "BlockType": "TABLE", "Relationships": [{"Type": "CHILD", "Ids": ["c"]}]}
    assert render_table(table, by_id) == " | a/b"


def test_no_blocks_gives_no_pages() -> None:
    assert blocks_to_pages([]) == []
