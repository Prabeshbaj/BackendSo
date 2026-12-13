import json
from types import SimpleNamespace
from typing import Any

import boto3
import pytest
from moto import mock_aws

from handlers import compare as compare_handler
from handlers.extract import prior_lookup_key, registry_update
from soc.compare import CompareError, ModelChange, ModelDiff, compare, number_items

TABLE = "reg"
BUCKET = "soc-test"


def extraction(
    period_end: str, system: str = "Example Platform", exceptions: int = 1
) -> dict[str, Any]:
    return {
        "vendor": "Example Vendor Inc.",
        "system_name": system,
        "report_type": "SOC 2",
        "report_kind": "Type II",
        "period_start": None,
        "period_end": period_end,
        "service_auditor": "Synthetic Audit LLP",
        "opinion": "unqualified",
        "opinion_basis": None,
        "opinion_cite": {"page": 4, "excerpt": "suitably designed"},
        "in_scope_services": ["Hosting"],
        "exceptions": [
            {
                "control_id": f"CC{i}",
                "description": f"ex {i}",
                "management_response": None,
                "cite": {"page": 9, "excerpt": f"exception {i}"},
            }
            for i in range(exceptions)
        ],
        "cuecs": [],
        "subservice_orgs": [],
        "disclosed_changes_or_incidents": [],
        "trust_services_categories": ["Security"],
    }


def change(**over: Any) -> ModelChange:
    base = {
        "category": "exceptions",
        "change_type": "added",
        "title": "New exception",
        "prior_item_id": None,
        "current_item_id": "exceptions[1]",
        "explanation": "A new exception was reported.",
        "suggested_impact": "negative",
    }
    base.update(over)
    return ModelChange.model_validate(base)


class FakeMessages:
    def __init__(self, diff: ModelDiff | None, stop_reason: str = "end_turn") -> None:
        self.diff, self.stop_reason, self.calls = diff, stop_reason, []

    def parse(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return SimpleNamespace(
            parsed_output=self.diff,
            stop_reason=self.stop_reason,
            usage=SimpleNamespace(input_tokens=10, output_tokens=5),
        )


def client(diff: ModelDiff | None, stop: str = "end_turn") -> Any:
    return SimpleNamespace(messages=FakeMessages(diff, stop))


def test_number_items_adds_item_ids() -> None:
    out = number_items(extraction("2025-12-31"))
    assert out["exceptions"][0]["item_id"] == "exceptions[0]"
    assert out["in_scope_services"][0] == {"item_id": "in_scope_services[0]", "value": "Hosting"}


def test_changes_resolved_with_pages_and_marked_suggested() -> None:
    prior, current = extraction("2024-12-31"), extraction("2025-12-31", exceptions=2)
    fake = client(ModelDiff(changes=[change()]))
    changes, meta = compare(fake, "m", "SOC 2", prior, current)
    [c] = changes
    assert c["current"]["page"] == 9 and c["prior"] is None
    assert c["impact_is_suggested"] is True and c["analyst_decision"] is None
    assert meta["prompt_version"] == "compare_v1"
    content = fake.messages.calls[0]["messages"][0]["content"]
    assert "<prior>" in content and "<current>" in content
    assert "Example Vendor" not in fake.messages.calls[0]["system"]


def test_unknown_item_ref_fails_run() -> None:
    with pytest.raises(CompareError, match="UnknownItemRef"):
        compare(
            client(ModelDiff(changes=[change(current_item_id="exceptions[7]")])),
            "m",
            "SOC 2",
            extraction("2024-12-31"),
            extraction("2025-12-31"),
        )


@pytest.mark.parametrize("stop", ["max_tokens", "refusal"])
def test_cut_off_fails_run(stop: str) -> None:
    with pytest.raises(CompareError, match=stop):
        compare(
            client(ModelDiff(changes=[]), stop),
            "m",
            "SOC 2",
            extraction("2024-12-31"),
            extraction("2025-12-31"),
        )


def _setup() -> tuple[Any, Any]:
    s3 = boto3.client("s3", region_name="us-east-2")
    s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "us-east-2"})
    ddb = boto3.client("dynamodb", region_name="us-east-2")
    attrs = ["PK", "SK", "GSI2PK", "GSI2SK"]
    ddb.create_table(
        TableName=TABLE,
        KeySchema=[
            {"AttributeName": "PK", "KeyType": "HASH"},
            {"AttributeName": "SK", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[{"AttributeName": a, "AttributeType": "S"} for a in attrs],
        GlobalSecondaryIndexes=[
            {
                "IndexName": "GSI2",
                "KeySchema": [
                    {"AttributeName": "GSI2PK", "KeyType": "HASH"},
                    {"AttributeName": "GSI2SK", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    return s3, ddb


def _store(
    s3: Any, ddb: Any, vendor: str, year: str, rid: str, data: dict[str, Any]
) -> dict[str, Any]:
    key = f"vendors/{vendor}/{year}/{rid}/extraction.json"
    s3.put_object(Bucket=BUCKET, Key=key, Body=json.dumps({"data": data}))
    event = {
        "vendorId": vendor,
        "reportId": rid,
        "bucket": BUCKET,
        "key": f"vendors/{vendor}/{year}/{rid}/report.pdf",
        "extraction": {"extractionKey": key},
    }
    ddb.update_item(
        TableName=TABLE,
        Key={"PK": {"S": f"VENDOR#{vendor}"}, "SK": {"S": f"REPORT#{rid}"}},
        **registry_update(
            event,
            data["report_type"],
            data["system_name"],
            data["period_end"],
            key,
            {"model": "m", "prompt_version": "v"},
        ),
    )
    return event


@mock_aws
def test_no_prior_sets_status() -> None:
    s3, ddb = _setup()
    _store(s3, ddb, "other", "2024", "x0", extraction("2024-12-31"))  # another vendor's report
    _store(s3, ddb, "v1", "2024", "s0", extraction("2024-12-31", system="Other System"))
    ev = _store(s3, ddb, "v1", "2025", "r1", extraction("2025-12-31"))
    out = compare_handler.run(ev, s3, client(None), ddb, TABLE, "m")
    assert out == {"status": "NO_PRIOR"}


@mock_aws
def test_picks_latest_prior_and_writes_diff() -> None:
    s3, ddb = _setup()
    _store(s3, ddb, "v1", "2023", "r-2023", extraction("2023-12-31"))
    _store(s3, ddb, "v1", "2024", "r-2024", extraction("2024-12-31"))
    ev = _store(s3, ddb, "v1", "2025", "r-2025", extraction("2025-12-31", exceptions=2))
    out = compare_handler.run(ev, s3, client(ModelDiff(changes=[change()])), ddb, TABLE, "m")
    assert out == {"status": "READY_FOR_REVIEW"}
    diff = json.loads(
        s3.get_object(Bucket=BUCKET, Key="vendors/v1/2025/r-2025/diff.json")["Body"].read()
    )
    assert diff["prior_report_id"] == "r-2024"
    assert len(diff["changes"]) == 1
    item = ddb.get_item(
        TableName=TABLE, Key={"PK": {"S": "VENDOR#v1"}, "SK": {"S": "REPORT#r-2025"}}
    )["Item"]
    assert item["status"]["S"] == "READY_FOR_REVIEW"


def test_lookup_key_normalises_system_name() -> None:
    assert (
        prior_lookup_key("v1", "SOC 2", "  Example   PLATFORM ")
        == "VENDOR#v1#SOC 2#example platform"
    )
