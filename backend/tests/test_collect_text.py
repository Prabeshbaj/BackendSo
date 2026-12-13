import json
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.stub import Stubber
from moto import mock_aws

from handlers import collect_text

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "textract_two_pages.json").read_text())
EVENT = {
    "bucket": "soc-test",
    "key": "vendors/v1/2026/r1/report.pdf",
    "vendorId": "v1",
    "reportId": "r1",
    "tx": {"JobId": "job-1"},
}


def _textract_with(responses: list[dict[str, Any]], tokens: list[str | None]) -> Any:
    client = boto3.client("textract", region_name="us-east-2")
    stub = Stubber(client)
    for resp, token in zip(responses, tokens, strict=True):
        params: dict[str, Any] = {"JobId": "job-1", "MaxResults": 1000}
        if token:
            params["NextToken"] = token
        stub.add_response("get_document_analysis", resp, params)
    stub.activate()
    return client


@mock_aws
def test_pages_through_next_token_and_writes_pages_json() -> None:
    s3 = boto3.client("s3", region_name="us-east-2")
    s3.create_bucket(
        Bucket="soc-test", CreateBucketConfiguration={"LocationConstraint": "us-east-2"}
    )
    textract = _textract_with(FIXTURE["responses"], [None, "t1"])

    out = collect_text.run(EVENT, textract, s3)

    assert out == {"pagesKey": "vendors/v1/2026/r1/pages.json"}
    body = json.loads(s3.get_object(Bucket="soc-test", Key=out["pagesKey"])["Body"].read())
    assert [p["page"] for p in body] == [1, 2]
    assert body[0]["tables"] == ["Control | Test | Result\nCC6.1 | Inspected logs | "]


@mock_aws
def test_rerun_overwrites_same_key() -> None:
    s3 = boto3.client("s3", region_name="us-east-2")
    s3.create_bucket(
        Bucket="soc-test", CreateBucketConfiguration={"LocationConstraint": "us-east-2"}
    )
    for _ in range(2):
        textract = _textract_with(FIXTURE["responses"], [None, "t1"])
        collect_text.run(EVENT, textract, s3)
    keys = [o["Key"] for o in s3.list_objects_v2(Bucket="soc-test")["Contents"]]
    assert keys == ["vendors/v1/2026/r1/pages.json"]


def test_not_succeeded_raises() -> None:
    textract = _textract_with([{"JobStatus": "FAILED", "Blocks": []}], [None])
    with pytest.raises(RuntimeError, match="FAILED"):
        collect_text.run(EVENT, textract, None)


def test_empty_document_raises() -> None:
    textract = _textract_with([{"JobStatus": "SUCCEEDED", "Blocks": []}], [None])
    with pytest.raises(RuntimeError, match="no text"):
        collect_text.run(EVENT, textract, None)
