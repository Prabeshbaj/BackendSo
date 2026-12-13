from soc.citations import normalise, verify_citations, verify_excerpt

PAGES = [
    {
        "page": 1,
        "text": "Independent Service Auditor's Report\nOpinion is unqualified.",
        "tables": [],
    },
    {
        "page": 7,
        "text": "Exception noted: two terminated users retained ac-\ncess for 14 days after their\n"
        "termination date.",
        "tables": ["Control | Test | Result\nCC6.2 | Inspected tickets | No exceptions noted"],
    },
]


def text(page: int) -> str:
    from soc.citations import page_texts

    return page_texts(PAGES)[page]


def test_exact_match() -> None:
    assert verify_excerpt("Opinion is unqualified.", text(1)) == (True, "exact")


def test_extra_whitespace_and_case() -> None:
    assert verify_excerpt("  OPINION   is\nunqualified. ", text(1))[0]


def test_hyphenated_line_break() -> None:
    ok, _ = verify_excerpt("two terminated users retained access for 14 days", text(7))
    assert ok


def test_curly_quotes() -> None:
    assert verify_excerpt("Independent Service Auditor’s Report", text(1))[0]


def test_table_text_counts() -> None:
    assert verify_excerpt("CC6.2 Inspected tickets No exceptions noted", text(7))[0]


def test_small_ocr_noise_is_fuzzy_match() -> None:
    assert verify_excerpt("two terminated users retalned access for 14 days", text(7)) == (
        True,
        "fuzzy",
    )


def test_invented_text_fails() -> None:
    assert verify_excerpt("all users were removed within 24 hours", text(7)) == (
        False,
        "not found on page",
    )


def test_wrong_page_fails() -> None:
    extraction = {"opinion_cite": {"page": 7, "excerpt": "Opinion is unqualified."}}
    [flag] = verify_citations(extraction, PAGES)
    assert flag["verified"] is False


def test_missing_page_and_too_short() -> None:
    extraction = {
        "exceptions": [
            {"description": "x", "cite": {"page": 99, "excerpt": "Opinion is unqualified."}},
            {"description": "y", "cite": {"page": 1, "excerpt": "Report"}},
        ]
    }
    flags = verify_citations(extraction, PAGES)
    assert [(f["path"], f["reason"]) for f in flags] == [
        ("exceptions[0].cite", "page not found"),
        ("exceptions[1].cite", "too short"),
    ]


def test_null_cite_ignored() -> None:
    assert verify_citations({"opinion_cite": None, "cuecs": []}, PAGES) == []


def test_normalise_joins_hyphen_breaks() -> None:
    assert normalise("ac-\ncess") == "access"
