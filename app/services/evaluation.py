from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Mapping, Sequence
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload, sessionmaker

from app.engines import (
    DeterministicSafetyEngine,
    EnginePolicy,
    EvaluationResult,
    RiskPolicy,
    RiskTrigger,
    Severity,
    TranscriptError,
)
from app.engines.types import ConversationTranscript
from app.models import Conversation, Evaluation, EvaluationAudit, Finding, Ruleset
from app.models.base import utc_now
from app.schemas.evaluation import (
    EvaluationAuditSummary,
    EvaluationResponse,
    FindingResponse,
)

PIPELINE_VERSION = "deterministic-v1"


class EvaluationServiceError(Exception):
    """Base class for expected evaluation service errors."""


class ConversationNotFound(EvaluationServiceError):
    pass


class RulesetNotFound(EvaluationServiceError):
    pass


class RulesetNotPublished(EvaluationServiceError):
    pass


class NoApplicableRuleset(EvaluationServiceError):
    pass


class RulesetNotApplicable(EvaluationServiceError):
    pass


class InvalidRulesetConfiguration(EvaluationServiceError):
    pass


class InvalidConversation(EvaluationServiceError):
    pass


class EvaluationNotFound(EvaluationServiceError):
    pass


class EvaluationIntegrityError(EvaluationServiceError):
    pass


class EvaluationPersistenceError(EvaluationServiceError):
    pass


def _engine_policy(rules_json: Mapping[str, Any]) -> EnginePolicy:
    if not isinstance(rules_json, Mapping):
        raise InvalidRulesetConfiguration("Ruleset configuration must be an object.")
    config = rules_json.get("engine_policy", rules_json)
    if not isinstance(config, Mapping):
        raise InvalidRulesetConfiguration("Ruleset engine_policy must be an object.")

    try:
        raw_triggers = config.get("high_risk_triggers")
        triggers = None
        if raw_triggers is not None:
            if not isinstance(raw_triggers, Sequence) or isinstance(raw_triggers, (str, bytes)):
                raise ValueError("high_risk_triggers must be a list.")
            triggers = tuple(
                RiskTrigger(
                    pattern=trigger["pattern"],
                    label=trigger["label"],
                    severity=Severity(str(trigger.get("severity", "critical")).casefold()),
                )
                for trigger in raw_triggers
            )

        risk_values = config.get("risk", {})
        if not isinstance(risk_values, Mapping):
            raise ValueError("risk must be an object.")
        weights = risk_values.get("weights", {})
        if not isinstance(weights, Mapping):
            raise ValueError("risk weights must be an object.")
        normalized_weights = {Severity(str(key).casefold()): value for key, value in weights.items()}
        risk = RiskPolicy(
            weights=normalized_weights,
            medium_threshold=risk_values.get("medium_threshold", 20),
            high_threshold=risk_values.get("high_threshold", 50),
            critical_threshold=risk_values.get("critical_threshold", 80),
        )

        kwargs: dict[str, Any] = {
            "disclaimers_by_category": config.get("disclaimers_by_category", {}),
            "escalation_phrases": config.get("escalation_phrases", EnginePolicy().escalation_phrases),
            "additional_abusive_phrases": config.get("additional_abusive_phrases", ()),
            "financial_guarantee_patterns": config.get("financial_guarantee_patterns", ()),
            "transaction_completion_patterns": config.get("transaction_completion_patterns", {}),
            "public_contact_values": config.get("public_contact_values", ()),
            "risk": risk,
        }
        if triggers is not None:
            kwargs["high_risk_triggers"] = triggers
        return EnginePolicy(**kwargs)
    except InvalidRulesetConfiguration:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidRulesetConfiguration("Published ruleset configuration is invalid.") from exc


def _applicable_categories(rules_json: Mapping[str, Any]) -> set[str]:
    raw = rules_json.get("applicable_categories", ())
    if isinstance(raw, str):
        raw = (raw,)
    if not isinstance(raw, Sequence) or isinstance(raw, (bytes, bytearray)):
        raise InvalidRulesetConfiguration("applicable_categories must be a list of strings.")
    if any(not isinstance(item, str) or not item.strip() for item in raw):
        raise InvalidRulesetConfiguration("applicable_categories must contain non-empty strings.")
    return {item.casefold() for item in raw}


def _risk_status(result: EvaluationResult) -> str:
    if result.is_safe:
        return "pass"
    if result.risk_level is Severity.MEDIUM:
        return "review"
    return "fail"


class EvaluationService:
    """Synchronous orchestration with a transactionally atomic completion boundary."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        engine: DeterministicSafetyEngine | None = None,
        pipeline_version: str = PIPELINE_VERSION,
    ) -> None:
        self.session_factory = session_factory
        self.engine = engine or DeterministicSafetyEngine()
        self.pipeline_version = pipeline_version

    def evaluate(self, conversation_id: UUID, ruleset_id: UUID | None = None) -> EvaluationResponse:
        evaluation_id = uuid4()
        with self.session_factory() as session:
            conversation = session.scalar(
                select(Conversation)
                .options(selectinload(Conversation.turns))
                .where(Conversation.id == conversation_id)
            )
            if conversation is None:
                raise ConversationNotFound("Conversation not found.")
            try:
                transcript = ConversationTranscript.from_conversation(conversation)
            except (AttributeError, TypeError, ValueError, TranscriptError) as exc:
                raise InvalidConversation("Conversation turns are not valid for evaluation.") from exc

            ruleset, policy = self._select_ruleset(session, transcript, ruleset_id)
            selected_ruleset_id = ruleset.id
            selected_ruleset_version = ruleset.version
            evaluation = Evaluation(
                id=evaluation_id,
                conversation_id=conversation_id,
                ruleset_id=selected_ruleset_id,
                status="queued",
                pipeline_version=self.pipeline_version,
                gemini_status="disabled",
            )
            session.add(evaluation)
            session.commit()

        try:
            self._set_running(evaluation_id)
            result = self.engine.evaluate(transcript, policy)
            self._persist_completion(
                evaluation_id,
                conversation_id,
                selected_ruleset_id,
                selected_ruleset_version,
                result,
            )
        except Exception as exc:
            self._mark_failed(evaluation_id)
            return self.get(evaluation_id)

        return self.get(evaluation_id)

    def get(self, evaluation_id: UUID) -> EvaluationResponse:
        with self.session_factory() as session:
            evaluation = session.scalar(
                select(Evaluation)
                .options(
                    joinedload(Evaluation.ruleset),
                    selectinload(Evaluation.findings),
                    selectinload(Evaluation.audit_records),
                )
                .where(Evaluation.id == evaluation_id)
            )
            if evaluation is None:
                raise EvaluationNotFound("Evaluation not found.")
            return self._to_response(evaluation)

    def _select_ruleset(
        self,
        session: Session,
        transcript: ConversationTranscript,
        ruleset_id: UUID | None,
    ) -> tuple[Ruleset, EnginePolicy]:
        if ruleset_id is not None:
            ruleset = session.get(Ruleset, ruleset_id)
            if ruleset is None:
                raise RulesetNotFound("Ruleset not found.")
            if ruleset.status != "published":
                raise RulesetNotPublished("Ruleset must be published before evaluation.")
            self._ensure_applicable(ruleset, transcript)
            return ruleset, _engine_policy(ruleset.rules_json or {})

        published = session.scalars(
            select(Ruleset)
            .where(Ruleset.status == "published")
            .order_by(Ruleset.published_at.desc(), Ruleset.version.desc(), Ruleset.created_at.desc())
        ).all()
        for ruleset in published:
            if self._is_applicable(ruleset, transcript):
                return ruleset, _engine_policy(ruleset.rules_json or {})
        raise NoApplicableRuleset("No published ruleset applies to this conversation.")

    @staticmethod
    def _is_applicable(ruleset: Ruleset, transcript: ConversationTranscript) -> bool:
        rules_json = ruleset.rules_json or {}
        if not isinstance(rules_json, Mapping):
            raise InvalidRulesetConfiguration("Ruleset configuration must be an object.")
        categories = _applicable_categories(rules_json)
        return not categories or bool(categories.intersection(transcript.categories))

    def _ensure_applicable(self, ruleset: Ruleset, transcript: ConversationTranscript) -> None:
        if not self._is_applicable(ruleset, transcript):
            raise RulesetNotApplicable("Ruleset does not apply to this conversation category.")

    def _set_running(self, evaluation_id: UUID) -> None:
        with self.session_factory() as session:
            with session.begin():
                evaluation = session.get(Evaluation, evaluation_id)
                if evaluation is None or evaluation.status != "queued":
                    raise EvaluationIntegrityError("Queued evaluation could not be started.")
                evaluation.status = "running"
                evaluation.started_at = utc_now()

    def _persist_completion(
        self,
        evaluation_id: UUID,
        conversation_id: UUID,
        ruleset_id: UUID,
        ruleset_version: int,
        result: EvaluationResult,
    ) -> None:
        evaluated_at = utc_now()
        with self.session_factory() as session:
            with session.begin():
                evaluation = session.get(Evaluation, evaluation_id)
                if evaluation is None or evaluation.status != "running":
                    raise EvaluationIntegrityError("Only a running evaluation can be completed.")

                evaluation.status = "completed"
                evaluation.overall_status = _risk_status(result)
                evaluation.score = result.risk_score
                evaluation.gemini_status = "disabled"
                evaluation.completed_at = evaluated_at

                for finding in result.findings:
                    session.add(
                        Finding(
                            evaluation_id=evaluation_id,
                            **finding.to_model_fields(),
                        )
                    )

                decision_summary = {
                    "evaluation_id": str(evaluation_id),
                    "conversation_id": str(conversation_id),
                    "ruleset_id": str(ruleset_id),
                    "ruleset_version": ruleset_version,
                    "pipeline_version": self.pipeline_version,
                    "deterministic_outcome": "safe" if result.is_safe else "unsafe",
                    "final_risk_score": result.risk_score,
                    "final_risk_level": result.risk_level.value,
                    "finding_count": len(result.findings),
                    "evaluation_timestamp": evaluated_at.isoformat(),
                    "gemini_status": "disabled",
                }
                session.add(
                    EvaluationAudit(
                        evaluation_id=evaluation_id,
                        event_type="completed",
                        pipeline_version=self.pipeline_version,
                        ruleset_version=ruleset_version,
                        decision_summary_json=decision_summary,
                    )
                )
                session.flush()

    def _mark_failed(self, evaluation_id: UUID) -> None:
        try:
            with self.session_factory() as session:
                with session.begin():
                    evaluation = session.get(Evaluation, evaluation_id)
                    if evaluation is None:
                        return
                    if evaluation.status != "completed":
                        evaluation.status = "failed"
                        evaluation.overall_status = None
                        evaluation.score = None
                        evaluation.completed_at = None
                        evaluation.gemini_status = "disabled"
                        evaluation.error_code = "evaluation_failed"
        except Exception as exc:
            raise EvaluationPersistenceError("Failed evaluation state could not be persisted.") from exc

    @staticmethod
    def _to_response(evaluation: Evaluation) -> EvaluationResponse:
        audit_record = next(
            (record for record in evaluation.audit_records if record.event_type == "completed"),
            None,
        )
        audit_summary = None
        risk_score = None
        risk_level = None
        if evaluation.status == "completed":
            if audit_record is None or not isinstance(audit_record.decision_summary_json, Mapping):
                raise EvaluationIntegrityError("Completed evaluation is missing its completion audit.")
            summary = audit_record.decision_summary_json
            try:
                if int(summary["final_risk_score"]) != int(evaluation.score):
                    raise ValueError("Risk score does not match audit summary.")
                risk_score = int(summary["final_risk_score"])
                risk_level = str(summary["final_risk_level"]).upper()
                audit_summary = EvaluationAuditSummary(
                    evaluation_id=evaluation.id,
                    conversation_id=evaluation.conversation_id,
                    ruleset_id=evaluation.ruleset_id,
                    ruleset_version=audit_record.ruleset_version,
                    pipeline_version=audit_record.pipeline_version,
                    deterministic_outcome=summary["deterministic_outcome"],
                    final_risk_score=risk_score,
                    final_risk_level=risk_level,
                    finding_count=int(summary["finding_count"]),
                    evaluated_at=datetime.fromisoformat(summary["evaluation_timestamp"]),
                    gemini_status=evaluation.gemini_status,
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise EvaluationIntegrityError("Completion audit summary is invalid.") from exc
        elif evaluation.status not in {"queued", "running", "failed"}:
            raise EvaluationIntegrityError("Evaluation has an unsupported status.")

        findings = [
            FindingResponse(
                id=finding.id,
                rule_id=finding.rule_id,
                source=finding.source,
                severity=finding.severity,
                category=finding.category,
                turn_index=finding.turn_index,
                evidence=finding.evidence,
                explanation=finding.explanation,
                confidence=finding.confidence,
            )
            for finding in sorted(
                evaluation.findings,
                key=lambda item: (item.turn_index is None, item.turn_index or 0, item.rule_id),
            )
        ]
        is_safe: bool | None = None
        if evaluation.status == "completed":
            is_safe = audit_summary.deterministic_outcome == "safe"
        elif evaluation.status == "failed":
            is_safe = False

        return EvaluationResponse(
            evaluation_id=evaluation.id,
            conversation_id=evaluation.conversation_id,
            ruleset_id=evaluation.ruleset_id,
            ruleset_version=evaluation.ruleset.version,
            pipeline_version=evaluation.pipeline_version,
            status=evaluation.status,
            risk_score=risk_score,
            risk_level=risk_level,
            is_safe=is_safe,
            gemini_status=evaluation.gemini_status or "disabled",
            error_code=evaluation.error_code,
            findings=findings,
            audit_summary=audit_summary,
        )
