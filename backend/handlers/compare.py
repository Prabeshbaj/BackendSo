"""compare step (T-17): find the prior report (same vendor, type and system, D-24), have Claude
compare the two extractions (D-09) and write diff.json.

Returns {"status": "READY_FOR_REVIEW"} or {"status": "NO_PRIOR"}.
"""

import json
import logging
import os
from typing import Any

import boto3

from handlers.extract import prior_lookup_key
from soc.compare import compare

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def _get_json(s3: Any, bucket: str, key: str) -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
    return doc


def find_prior(
    ddb: Any, table: str, vendor_id: str, report_type: str, system: str, period_end: str
) -> dict[str, Any] | None:
    resp = ddb.query(
        TableName=table,
        IndexName="GSI2",
        KeyConditionExpression="GSI2PK = :pk AND GSI2SK < :end",
        ExpressionAttributeValues={
            ":pk": {"S": prior_lookup_key(vendor_id, report_type, system)},
            ":end": {"S": period_end},
        },
        ScanIndexForward=False,
        Limit=1,
    )
    items: list[dict[str, Any]] = resp.get("Items", [])
    return items[0] if items else None


def _set_status(ddb: Any, table: str, event: dict[str, Any], status: str, **extra: str) -> None:
    sets = ["#s = :s"] + [f"{k} = :{k}" for k in extra]
    values = {":s": {"S": status}, **{f":{k}": {"S": v} for k, v in extra.items()}}
    ddb.update_item(
        TableName=table,
        Key={
            "PK": {"S": f"VENDOR#{event['vendorId']}"},
            "SK": {"S": f"REPORT#{event['reportId']}"},
        },
        UpdateExpression="SET " + ", ".join(sets),
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues=values,
    )


def run(
    event: dict[str, Any], s3: Any, bedrock: Any, ddb: Any, table: str, model_id: str
) -> dict[str, Any]:
    bucket = event["bucket"]
    current_doc = _get_json(s3, bucket, event["extraction"]["extractionKey"])
    current = current_doc["data"]
    period_end = current.get("period_end")
    prior_item = None
    if period_end:
        prior_item = find_prior(
            ddb,
            table,
            event["vendorId"],
            current["report_type"],
            current["system_name"],
            period_end,
        )
    log = {"step": "compare", "vendorId": event.get("vendorId"), "reportId": event.get("reportId")}
    if prior_item is None:
        _set_status(ddb, table, event, "NO_PRIOR")
        logger.info(json.dumps({**log, "status": "NO_PRIOR"}))
        return {"status": "NO_PRIOR"}

    prior_key = prior_item["extractionKey"]["S"]
    prior = _get_json(s3, bucket, prior_key)["data"]
    changes, meta = compare(bedrock, model_id, current["report_type"], prior, current)
    key = event["key"].rsplit("/", 1)[0] + "/diff.json"
    body = {
        "prior_report_id": prior_item["SK"]["S"].removeprefix("REPORT#"),
        "prior_extraction_key": prior_key,
        "current_extraction_key": event["extraction"]["extractionKey"],
        "changes": changes,
        **meta,
    }
    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=json.dumps(body).encode("utf-8"),
        ContentType="application/json",
    )
    _set_status(
        ddb, table, event, "READY_FOR_REVIEW", diffKey=key, priorReportId=body["prior_report_id"]
    )
    logger.info(
        json.dumps(
            {
                **log,
                "status": "READY_FOR_REVIEW",
                "changes": len(changes),
                "inputTokens": meta["input_tokens"],
                "outputTokens": meta["output_tokens"],
            }
        )
    )
    return {"status": "READY_FOR_REVIEW"}


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    from anthropic import AnthropicBedrock

    bedrock = AnthropicBedrock(aws_region=os.environ["AWS_REGION"], max_retries=3)
    return run(
        event,
        boto3.client("s3"),
        bedrock,
        boto3.client("dynamodb"),
        os.environ["TABLE_NAME"],
        os.environ["MODEL_ID"],
    )
