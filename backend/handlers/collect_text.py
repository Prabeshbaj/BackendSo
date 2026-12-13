"""collect_text step (T-15): page through a finished Textract job and write pages.json.

Input (from the state machine): {"bucket", "key", "vendorId", "reportId", "tx": {"JobId"}}.
Output: {"pagesKey": "<same folder as the PDF>/pages.json"}.

Idempotent: re-running overwrites pages.json. Logs ids and keys only, never report text.
"""

import json
import logging
from typing import Any

import boto3

from soc.textract import blocks_to_pages

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def fetch_blocks(textract: Any, job_id: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    token: str | None = None
    while True:
        kwargs: dict[str, Any] = {"JobId": job_id, "MaxResults": 1000}
        if token:
            kwargs["NextToken"] = token
        resp = textract.get_document_analysis(**kwargs)
        status = resp.get("JobStatus")
        if status != "SUCCEEDED":
            # The state machine only calls us on SUCCEEDED; anything else is a bug upstream.
            raise RuntimeError(f"Textract job status is {status}, expected SUCCEEDED")
        blocks.extend(resp.get("Blocks", []))
        token = resp.get("NextToken")
        if not token:
            return blocks


def run(event: dict[str, Any], textract: Any, s3: Any) -> dict[str, Any]:
    bucket, key = event["bucket"], event["key"]
    job_id = event["tx"]["JobId"]
    pages = blocks_to_pages(fetch_blocks(textract, job_id))
    if not pages:
        raise RuntimeError("Textract returned no text for this document")
    pages_key = key.rsplit("/", 1)[0] + "/pages.json"
    s3.put_object(
        Bucket=bucket,
        Key=pages_key,
        Body=json.dumps(pages).encode("utf-8"),
        ContentType="application/json",
    )
    logger.info(
        json.dumps(
            {
                "step": "collect_text",
                "vendorId": event.get("vendorId"),
                "reportId": event.get("reportId"),
                "pagesKey": pages_key,
                "pageCount": len(pages),
            }
        )
    )
    return {"pagesKey": pages_key}


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    return run(event, boto3.client("textract"), boto3.client("s3"))
