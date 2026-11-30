"""Static checks on infra/templates (infra/CLAUDE.md rules 4 and 5). No AWS calls."""

import json
from pathlib import Path
from typing import Any

import pytest
from cfnlint.decode import cfn_yaml

INFRA = Path(__file__).resolve().parents[2] / "infra"


def load(name: str) -> dict[str, Any]:
    return dict(cfn_yaml.load(str(INFRA / "templates" / f"{name}.yaml")))


def resources(tpl: dict[str, Any], rtype: str) -> dict[str, Any]:
    return {k: v for k, v in tpl["Resources"].items() if v["Type"] == rtype}


def actions(role: dict[str, Any]) -> set[str]:
    found: set[str] = set()
    for policy in role["Properties"].get("Policies", []):
        for stmt in policy["PolicyDocument"]["Statement"]:
            acts = stmt["Action"]
            found.update([acts] if isinstance(acts, str) else acts)
    return found


def all_roles() -> dict[str, set[str]]:
    roles: dict[str, set[str]] = {}
    for name in ("pipeline", "api"):
        for logical, role in resources(load(name), "AWS::IAM::Role").items():
            roles[logical] = actions(role)
    return roles


def test_only_extract_and_compare_can_call_bedrock() -> None:
    with_bedrock = {
        name
        for name, acts in all_roles().items()
        if any(a.startswith(("bedrock:", "bedrock-mantle:")) for a in acts)
    }
    assert with_bedrock == {"ExtractRole", "CompareRole"}


def test_only_state_machine_can_start_textract() -> None:
    roles = all_roles()
    starters = {n for n, a in roles.items() if "textract:StartDocumentAnalysis" in a}
    assert starters == {"StateMachineRole"}
    # collect_text may only read results of a job the state machine started.
    assert {a for a in roles["CollectTextRole"] if a.startswith("textract:")} == {
        "textract:GetDocumentAnalysis"
    }
    others = {n for n, a in roles.items() if any(x.startswith("textract:") for x in a)}
    assert others == {"StateMachineRole", "CollectTextRole"}


def test_no_wildcard_actions() -> None:
    for name, acts in all_roles().items():
        assert not any(a == "*" or a.endswith(":*") for a in acts), name


@pytest.mark.parametrize("name", ["bootstrap", "storage"])
def test_buckets_are_encrypted_private_and_versioned(name: str) -> None:
    buckets = resources(load(name), "AWS::S3::Bucket")
    assert buckets
    for bucket in buckets.values():
        props = bucket["Properties"]
        sse = props["BucketEncryption"]["ServerSideEncryptionConfiguration"][0]
        assert sse["ServerSideEncryptionByDefault"]["SSEAlgorithm"] == "aws:kms"
        assert all(props["PublicAccessBlockConfiguration"].values())
        assert props["VersioningConfiguration"]["Status"] == "Enabled"
        assert "LifecycleConfiguration" not in props  # retention is open (O-9)


def test_reports_bucket_uses_customer_managed_key() -> None:
    bucket = load("storage")["Resources"]["ReportsBucket"]["Properties"]
    sse = bucket["BucketEncryption"]["ServerSideEncryptionConfiguration"][0]
    assert "KMSMasterKeyID" in sse["ServerSideEncryptionByDefault"]


def test_registry_table() -> None:
    props = load("storage")["Resources"]["RegistryTable"]["Properties"]
    assert props["BillingMode"] == "PAY_PER_REQUEST"
    assert props["PointInTimeRecoverySpecification"]["PointInTimeRecoveryEnabled"] is True
    assert props["SSESpecification"]["SSEType"] == "KMS"
    gsis = {g["IndexName"]: g for g in props["GlobalSecondaryIndexes"]}
    assert set(gsis) == {"GSI1", "GSI2"}
    assert [k["AttributeName"] for k in gsis["GSI2"]["KeySchema"]] == ["GSI2PK", "GSI2SK"]


def test_model_id_is_a_parameter_not_hard_coded() -> None:
    raw = (INFRA / "templates" / "pipeline.yaml").read_text()
    assert "BedrockModelId" in load("pipeline")["Parameters"]
    assert "Default" not in load("pipeline")["Parameters"]["BedrockModelId"]
    assert "claude-" not in raw.replace("e.g. us.anthropic.claude-sonnet-5-5", "").replace(
        "e.g. anthropic.claude-sonnet-5-5", ""
    )


def test_state_machine_states() -> None:
    asl = json.loads((INFRA / "state_machine.asl.json").read_text())
    expected = {
        "StartTextract",
        "Wait",
        "Check",
        "Done?",
        "CollectText",
        "Extract",
        "Compare",
        "MarkFailed",
    }
    assert expected <= set(asl["States"])
    for name in ("CollectText", "Extract", "Compare"):
        assert asl["States"][name]["Catch"][0]["Next"] == "MarkFailed"
