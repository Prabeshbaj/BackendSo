import json
from types import SimpleNamespace
from typing import Any

import boto3
import pytest
from moto import mock_aws

from handlers import extract as extract_handler
from soc.extract import ExtractionError, extract, render_report
from soc.schemas import Soc2Extraction

PAGES = [
    {"page": 1, "text": "Example Vendor Inc. (synthetic)\nSOC 2 Type II report", "tables": []},
    {"page": 4, "text": "In our opinion, controls were suitably designed.", "tables": []},
    {"page": 9, "text": "Exception: one new hire lacked a background check.", "tables": []},
]


def soc2(**over: Any) -> Soc2Extraction:
    base: dict[str, Any] = {
        "vendor": "Example Vendor Inc.",
        "system_name": "Example Platform",
        "report_type": "SOC 2",
        "report_kind": "Type II",
        "period_start": "2025-01-01",
        "period_end": "2025-12-31",
        "service_auditor": "Synthetic Audit LLP",
        "opinion": "unqualified",
        "opinion_basis": None,
        "opinion_cite": {"page": 4, "excerpt": "controls were suitably designed"},
        "in_scope_services": ["Hosting"],
        "exceptions": [
            {
                "control_id": "CC1.4",
                "description": "Background check missing",
                "management_response": None,
                "cite": {"page": 9, "excerpt": "one new hire lacked a background check"},
            }
        ],
        "cuecs": [],
        "subservice_orgs": [],
        "disclosed_changes_or_incidents": [],
        "trust_services_categories": ["Security"],
    }
    base.update(over)
    return Soc2Extraction.model_validate(base)


class FakeMessages:
    def __init__(self, parsed: Any, stop_reason: str = "end_turn") -> None:
        self.parsed, self.stop_reason, self.calls = parsed, stop_reason, []

    def parse(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return SimpleNamespace(
            parsed_output=self.parsed,
            stop_reason=self.stop_reason,
            usage=SimpleNamespace(input_tokens=1000, output_tokens=200),
        )


def fake_client(parsed: Any, stop_reason: str = "end_turn") -> Any:
    return SimpleNamespace(messages=FakeMessages(parsed, stop_reason))


def test_report_text_only_in_user_message_inside_report_tags() -> None:
    client = fake_client(soc2())
    extract(client, "model-x", "SOC 2", PAGES)
    call = client.messages.calls[0]
    assert "Example Vendor" not in call["system"]
    content = call["messages"][0]["content"]
    assert content.startswith("<report>\n=== Page 1 ===")
    assert call["model"] == "model-x"
    assert call["output_format"] is Soc2Extraction


@pytest.mark.parametrize("reason", ["max_tokens", "refusal"])
def test_cut_off_or_refusal_raises(reason: str) -> None:
    with pytest.raises(ExtractionError, match=reason):
        extract(fake_client(soc2(), reason), "m", "SOC 2", PAGES)


def test_no_parsed_output_raises() -> None:
    with pytest.raises(ExtractionError, match="NoParsedOutput"):
        extract(fake_client(None), "m", "SOC 2", PAGES)


def test_type_mismatch_raises() -> None:
    with pytest.raises(ExtractionError, match="ReportTypeMismatch"):
        extract(fake_client(soc2(report_type="SOC 1")), "m", "SOC 2", PAGES)


def test_invalid_model_output_is_rejected_by_schema() -> None:
    with pytest.raises(ValueError):
        soc2(opinion="looks fine")


def test_render_report_includes_tables() -> None:
    out = render_report([{"page": 2, "text": "a", "tables": ["x | y"]}])
    assert out == "=== Page 2 ===\na\n\nx | y"


EVENT = {
    "bucket": "soc-test",
    "key": "vendors/v1/2026/r1/report.pdf",
    "vendorId": "v1",
    "reportId": "r1",
    "text": {"pagesKey": "vendors/v1/2026/r1/pages.json"},
}


def _setup_s3(metadata: dict[str, str]) -> Any:
    s3 = boto3.client("s3", region_name="us-east-2")
    s3.create_bucket(
        Bucket="soc-test", CreateBucketConfiguration={"LocationConstraint": "us-east-2"}
    )
    s3.put_object(Bucket="soc-test", Key=EVENT["key"], Body=b"%PDF-1.4", Metadata=metadata)
    s3.put_object(Bucket="soc-test", Key=EVENT["text"]["pagesKey"], Body=json.dumps(PAGES))
    return s3


@mock_aws
def test_handler_writes_extraction_with_citation_flags_and_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TABLE_NAME", "reg")
    s3 = _setup_s3({"report-type": "soc2"})
    ddb = boto3.client("dynamodb", region_name="us-east-2")
    ddb.create_table(
        TableName="reg",
        KeySchema=[
            {"AttributeName": "PK", "KeyType": "HASH"},
            {"AttributeName": "SK", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "PK", "AttributeType": "S"},
            {"AttributeName": "SK", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    bad = soc2(
        exceptions=[
            {
                "control_id": None,
                "description": "d",
                "management_response": None,
                "cite": {"page": 9, "excerpt": "all laptops were stolen in March"},
            }
        ]
    )
    out = extract_handler.run(EVENT, s3, fake_client(bad), ddb, "us.anthropic.test")

    assert out == {"extractionKey": "vendors/v1/2026/r1/extraction.json"}
    doc = json.loads(s3.get_object(Bucket="soc-test", Key=out["extractionKey"])["Body"].read())
    assert doc["model"] == "us.anthropic.test"
    assert doc["prompt_version"] == "extract_v1"
    assert {f["path"]: f["verified"] for f in doc["citation_flags"]} == {
        "opinion_cite": True,
        "exceptions[0].cite": False,
    }
    item = ddb.get_item(TableName="reg", Key={"PK": {"S": "VENDOR#v1"}, "SK": {"S": "REPORT#r1"}})
    assert item["Item"]["status"]["S"] == "EXTRACTED"


@mock_aws
def test_missing_report_type_fails_and_writes_nothing() -> None:
    s3 = _setup_s3({})
    with pytest.raises(ExtractionError, match="ReportTypeMissing"):
        extract_handler.run(EVENT, s3, fake_client(soc2()), None, "m")
    keys = [o["Key"] for o in s3.list_objects_v2(Bucket="soc-test")["Contents"]]
    assert "vendors/v1/2026/r1/extraction.json" not in keys
