"""Extraction schemas (architecture section 6). Claude's output is parsed into these and
validated; nothing unvalidated is stored (backend rule 1)."""

from typing import Literal

from pydantic import BaseModel, Field

ReportType = Literal["SOC 1", "SOC 2"]


class Cited(BaseModel):
    page: int = Field(description="Page number from the '=== Page N ===' marker")
    excerpt: str = Field(description="Short verbatim text copied from that page")


class ExceptionItem(BaseModel):
    control_id: str | None
    description: str
    management_response: str | None
    cite: Cited


class SubserviceOrg(BaseModel):
    name: str
    service: str
    method: Literal["carve-out", "inclusive", "not stated"]
    cite: Cited


class Cuec(BaseModel):
    text: str
    related_to: str | None = Field(description="Criterion (SOC 2) or control objective (SOC 1)")
    cite: Cited


class BaseExtraction(BaseModel):
    vendor: str
    system_name: str
    report_type: ReportType
    report_kind: Literal["Type I", "Type II", "not stated"]
    period_start: str | None = Field(description="ISO date; for Type I the 'as of' date")
    period_end: str | None = Field(description="ISO date")
    service_auditor: str | None
    opinion: Literal["unqualified", "qualified", "adverse", "disclaimer", "not stated"]
    opinion_basis: str | None
    opinion_cite: Cited | None
    in_scope_services: list[str]
    exceptions: list[ExceptionItem]
    cuecs: list[Cuec]
    subservice_orgs: list[SubserviceOrg]
    disclosed_changes_or_incidents: list[str]


class Soc1Extraction(BaseExtraction):
    control_objectives: list[str]


class Soc2Extraction(BaseExtraction):
    trust_services_categories: list[str]


SCHEMAS: dict[str, type[BaseExtraction]] = {"SOC 1": Soc1Extraction, "SOC 2": Soc2Extraction}
