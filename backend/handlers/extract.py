"""extract step (T-16): pages.json -> Claude on Bedrock -> extraction.json.

Report type comes from the event ("reportType", set by the API upload flow later) or, for a
file dropped straight into S3, from the PDF's object metadata `report-type` (soc1 or soc2).
Without either the run fails: we never guess the type.
"""

import json
import logging
import os
from typing import Any

import boto3
from soc.citations import verify_citations

from soc.extract import ExtractionError, extract

logger = logging.getLogger()
logger.setLevel(logging.INFO)

TYPE_ALIASES = {"soc1": "SOC 1", "soc 1": "SOC 1", "soc2": "SOC 2", "soc 2": "SOC 2"}


def report_type_for(event: dict[str, Any], s3: Any) -> str:
    raw = event.get("reportType")
    if not raw:
        head = s3.head_object(Bucket=event["bucket"], Key=event["key"])
        raw = head.get("Metadata", {}).get("report-type")
    rt = TYPE_ALIASES.get(str(raw or "").strip().lower())
    if rt is None:
        raise ExtractionError("ReportTypeMissing")
    return rt


def run(event: dict[str, Any], s3: Any, bedrock: Any, ddb: Any, model_id: str) -> dict[str, Any]:
    bucket = event["bucket"]
    pages = json.loads(s3.get_object(Bucket=bucket, Key=event["text"]["pagesKey"])["Body"].read())
    report_type = report_type_for(event, s3)
    result, meta = extract(bedrock, model_id, report_type, pages)
    data = result.model_dump()
    flags = verify_citations(data, pages)
    key = event["key"].rsplit("/", 1)[0] + "/extraction.json"
    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=json.dumps({"data": data, "citation_flags": flags, **meta}).encode("utf-8"),
        ContentType="application/json",
    )
    table = os.environ.get("TABLE_NAME")
    if ddb is not None and table:
        ddb.update_item(
            TableName=table,
            Key={
                "PK": {"S": f"VENDOR#{event['vendorId']}"},
                "SK": {"S": f"REPORT#{event['reportId']}"},
            },
            UpdateExpression="SET #s = :s, reportType = :t, modelId = :m, promptVersion = :p",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={
                ":s": {"S": "EXTRACTED"},
                ":t": {"S": report_type},
                ":m": {"S": meta["model"]},
                ":p": {"S": meta["prompt_version"]},
            },
        )
    unverified = sum(1 for f in flags if not f["verified"])
    logger.info(
        json.dumps(
            {
                "step": "extract",
                "vendorId": event.get("vendorId"),
                "reportId": event.get("reportId"),
                "extractionKey": key,
                "citations": len(flags),
                "citationsNotVerified": unverified,
                "inputTokens": meta["input_tokens"],
                "outputTokens": meta["output_tokens"],
            }
        )
    )
    return {"extractionKey": key}


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    from anthropic import AnthropicBedrock

    bedrock = AnthropicBedrock(aws_region=os.environ["AWS_REGION"], max_retries=3)
    return run(event, boto3.client("s3"), bedrock, boto3.client("dynamodb"), os.environ["MODEL_ID"])
