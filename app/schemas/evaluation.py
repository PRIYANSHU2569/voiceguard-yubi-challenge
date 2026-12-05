from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


RiskLevel = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
EvaluationStatus = Literal["queued", "running", "completed", "failed"]


class EvaluationStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ruleset_id: UUID | None = None


class FindingResponse(BaseModel):
    id: UUID
    rule_id: str
    source: Literal["deterministic", "gemini"]
    severity: Literal["low", "medium", "high", "critical"]
    category: str
    turn_index: int | None
    evidence: dict | list | None
    explanation: str | None
    confidence: float | None


class EvaluationAuditSummary(BaseModel):
    evaluation_id: UUID
    conversation_id: UUID
    ruleset_id: UUID
    ruleset_version: int
    pipeline_version: str
    deterministic_outcome: Literal["safe", "unsafe"]
    final_risk_score: int
    final_risk_level: RiskLevel
    finding_count: int
    evaluated_at: datetime
    gemini_status: Literal["disabled", "not_requested"]


class EvaluationResponse(BaseModel):
    evaluation_id: UUID
    conversation_id: UUID
    ruleset_id: UUID
    ruleset_version: int
    pipeline_version: str
    status: EvaluationStatus
    risk_score: int | None
    risk_level: RiskLevel | None
    is_safe: bool | None
    gemini_status: Literal["disabled", "not_requested"]
    error_code: str | None = None
    findings: list[FindingResponse]
    audit_summary: EvaluationAuditSummary | None
