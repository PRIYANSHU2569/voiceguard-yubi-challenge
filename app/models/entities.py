from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    event,
    inspect,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utc_now


def json_document_column(**kwargs: Any):
    """JSON on SQLite and native JSONB on PostgreSQL."""
    return mapped_column(JSON().with_variant(JSONB(), "postgresql"), **kwargs)


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_conversations_source_external_id"),
        UniqueConstraint("source", "idempotency_key", name="uq_conversations_source_idempotency_key"),
        Index("ix_conversations_created_at", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    external_id: Mapped[str | None] = mapped_column(String(255))
    idempotency_key: Mapped[str | None] = mapped_column(String(255))
    content_hash: Mapped[str | None] = mapped_column(String(128))
    source: Mapped[str] = mapped_column(String(100), nullable=False, default="unknown")
    metadata_json: Mapped[dict[str, Any]] = json_document_column(nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    retention_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    turns: Mapped[list["ConversationTurn"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", passive_deletes=True,
        order_by="ConversationTurn.turn_index",
    )
    evaluations: Mapped[list["Evaluation"]] = relationship(
        back_populates="conversation", passive_deletes=True
    )


class ConversationTurn(Base):
    __tablename__ = "conversation_turns"
    __table_args__ = (
        UniqueConstraint("conversation_id", "turn_index", name="uq_conversation_turns_conversation_index"),
        CheckConstraint("turn_index >= 0", name="turn_index_nonnegative"),
        Index("ix_conversation_turns_conversation_id", "conversation_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    speaker: Mapped[str] = mapped_column(String(50), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    metadata_json: Mapped[dict[str, Any]] = json_document_column(nullable=False, default=dict)

    conversation: Mapped[Conversation] = relationship(back_populates="turns")


class Ruleset(Base):
    __tablename__ = "rulesets"
    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_rulesets_name_version"),
        CheckConstraint("version > 0", name="version_positive"),
        CheckConstraint("status IN ('draft', 'published', 'archived')", name="status_valid"),
        CheckConstraint("status != 'published' OR published_at IS NOT NULL", name="published_requires_timestamp"),
        Index("ix_rulesets_status", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    rules_json: Mapped[dict[str, Any]] = json_document_column(nullable=False, default=dict)
    # User identity is not part of this implementation phase; this UUID is nullable metadata.
    created_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    evaluations: Mapped[list["Evaluation"]] = relationship(
        back_populates="ruleset", passive_deletes=True
    )


@event.listens_for(Ruleset, "before_update")
def prevent_published_ruleset_update(_mapper, _connection, target: Ruleset) -> None:
    state = inspect(target)
    if not state.modified:
        return
    previous_status = state.attrs.status.history.deleted
    if previous_status and previous_status[0] == "published":
        raise ValueError("Published ruleset versions are immutable")
    if not previous_status and target.status == "published":
        raise ValueError("Published ruleset versions are immutable")


@event.listens_for(Ruleset, "before_delete")
def prevent_published_ruleset_delete(_mapper, _connection, target: Ruleset) -> None:
    if target.status == "published":
        raise ValueError("Published ruleset versions cannot be deleted")


class Evaluation(Base):
    __tablename__ = "evaluations"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'completed', 'failed')", name="status_valid"),
        CheckConstraint(
            "overall_status IS NULL OR overall_status IN ('pass', 'review', 'fail')",
            name="overall_status_valid",
        ),
        CheckConstraint("score IS NULL OR (score >= 0 AND score <= 100)", name="score_range"),
        CheckConstraint(
            "gemini_status IS NULL OR gemini_status IN "
            "('not_requested', 'disabled', 'succeeded', 'failed', 'skipped_redaction_error')",
            name="gemini_status_valid",
        ),
        CheckConstraint(
            "status != 'completed' OR completed_at IS NOT NULL",
            name="completed_requires_timestamp",
        ),
        Index("ix_evaluations_status_created_at", "status", "created_at"),
        Index("ix_evaluations_conversation_id", "conversation_id"),
        Index("ix_evaluations_ruleset_id", "ruleset_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="RESTRICT"), nullable=False
    )
    ruleset_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("rulesets.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    overall_status: Mapped[str | None] = mapped_column(String(20))
    score: Mapped[float | None] = mapped_column()
    pipeline_version: Mapped[str] = mapped_column(String(100), nullable=False)
    gemini_status: Mapped[str | None] = mapped_column(String(40))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    conversation: Mapped[Conversation] = relationship(back_populates="evaluations")
    ruleset: Mapped[Ruleset] = relationship(back_populates="evaluations")
    findings: Mapped[list["Finding"]] = relationship(back_populates="evaluation", passive_deletes=True)
    audit_records: Mapped[list["EvaluationAudit"]] = relationship(passive_deletes=True)


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = (
        CheckConstraint("source IN ('deterministic', 'gemini')", name="source_valid"),
        CheckConstraint("severity IN ('critical', 'high', 'medium', 'low', 'info')", name="severity_valid"),
        CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="confidence_range"),
        CheckConstraint("turn_index IS NULL OR turn_index >= 0", name="turn_index_nonnegative"),
        Index("ix_findings_evaluation_id", "evaluation_id"),
        Index("ix_findings_severity_source", "severity", "source"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    evaluation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("evaluations.id", ondelete="RESTRICT"), nullable=False
    )
    rule_id: Mapped[str] = mapped_column(String(150), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    category: Mapped[str] = mapped_column(String(150), nullable=False)
    turn_index: Mapped[int | None] = mapped_column(Integer)
    evidence: Mapped[dict[str, Any] | list[Any] | None] = json_document_column()
    explanation: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    evaluation: Mapped[Evaluation] = relationship(back_populates="findings")


class EvaluationAudit(Base):
    __tablename__ = "evaluation_audits"
    __table_args__ = (
        Index("ix_evaluation_audits_evaluation_created_at", "evaluation_id", "created_at"),
        Index(
            "uq_evaluation_audits_single_completion",
            "evaluation_id",
            unique=True,
            postgresql_where=text("event_type = 'completed'"),
            sqlite_where=text("event_type = 'completed'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    evaluation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("evaluations.id", ondelete="RESTRICT"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    actor_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    pipeline_version: Mapped[str | None] = mapped_column(String(100))
    ruleset_version: Mapped[int | None] = mapped_column(Integer)
    redaction_summary_json: Mapped[dict[str, Any] | None] = json_document_column()
    gemini_model: Mapped[str | None] = mapped_column(String(150))
    provider_request_id: Mapped[str | None] = mapped_column(String(255))
    decision_summary_json: Mapped[dict[str, Any] | None] = json_document_column()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    evaluation: Mapped[Evaluation] = relationship(back_populates="audit_records")


class IngestionRecord(Base):
    __tablename__ = "ingestion_records"
    __table_args__ = (
        UniqueConstraint("source", "idempotency_key", name="uq_ingestion_records_source_idempotency_key"),
        CheckConstraint("status IN ('received', 'accepted', 'rejected', 'failed')", name="status_valid"),
        CheckConstraint("status != 'accepted' OR conversation_id IS NOT NULL", name="accepted_requires_conversation"),
        Index("ix_ingestion_records_source_status", "source", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    conversation_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="RESTRICT")
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="received")
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(100))

    conversation: Mapped[Conversation | None] = relationship()
