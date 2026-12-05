from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import create_database_engine
from app.models import (
    Base,
    Conversation,
    ConversationTurn,
    Evaluation,
    EvaluationAudit,
    Finding,
    IngestionRecord,
    Ruleset,
)


@pytest.fixture
def session(tmp_path) -> Session:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'models.sqlite3'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
        db.rollback()
    engine.dispose()


def conversation(session: Session, **overrides) -> Conversation:
    overrides.setdefault("source", "fixture")
    item = Conversation(**overrides)
    session.add(item)
    session.flush()
    return item


def ruleset(session: Session, **overrides) -> Ruleset:
    item = Ruleset(name="baseline", version=1, **overrides)
    session.add(item)
    session.flush()
    return item


def evaluation(session: Session, source: Conversation, rule_set: Ruleset) -> Evaluation:
    item = Evaluation(
        conversation=source,
        ruleset=rule_set,
        status="queued",
        pipeline_version="test-1",
    )
    session.add(item)
    session.flush()
    return item


def test_model_creation_and_relationships(session: Session) -> None:
    source = conversation(session, metadata_json={"channel": "demo"})
    source.turns.extend(
        [
            ConversationTurn(turn_index=1, speaker="agent", text="Hello"),
            ConversationTurn(turn_index=0, speaker="user", text="Hi"),
        ]
    )
    rule_set = ruleset(session, rules_json={"rules": []})
    result = evaluation(session, source, rule_set)
    finding = Finding(
        evaluation=result,
        rule_id="sample.rule",
        source="deterministic",
        severity="high",
        category="safety",
        evidence={"turn_index": 1},
    )
    audit = EvaluationAudit(
        evaluation=result,
        event_type="started",
        decision_summary_json={"status": "queued"},
    )
    ingestion = IngestionRecord(
        source="fixture",
        idempotency_key="request-1",
        payload_hash="hash-1",
        conversation=source,
        status="accepted",
    )
    session.add_all([finding, audit, ingestion])
    session.flush()

    assert isinstance(source.id, UUID)
    session.expire(source, ["turns"])
    assert [turn.turn_index for turn in source.turns] == [0, 1]
    assert source.turns[0].conversation is source
    assert result.conversation is source
    assert result.ruleset is rule_set
    assert result.findings == [finding]
    assert result.audit_records == [audit]
    assert audit.evaluation is result
    assert ingestion.conversation is source
    assert source.created_at.tzinfo is not None
    assert Conversation.__table__.c.created_at.type.timezone is True


def test_foreign_keys_reject_missing_parent_and_restrict_evaluated_conversation_delete(
    session: Session,
) -> None:
    orphan_turn = ConversationTurn(
        conversation_id=uuid4(), turn_index=0, speaker="user", text="orphan"
    )
    session.add(orphan_turn)
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()

    source = conversation(session)
    rule_set = ruleset(session)
    evaluation(session, source, rule_set)
    with pytest.raises(IntegrityError):
        session.delete(source)
        session.flush()


def test_unique_turn_index_and_conversation_idempotency_constraints(session: Session) -> None:
    source = conversation(session, idempotency_key="ingest-1")
    session.add(ConversationTurn(conversation=source, turn_index=0, speaker="user", text="one"))
    session.flush()
    session.add(ConversationTurn(conversation=source, turn_index=0, speaker="agent", text="two"))
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()

    conversation(session, idempotency_key="same-key")
    session.add(Conversation(source="fixture", idempotency_key="same-key"))
    with pytest.raises(IntegrityError):
        session.flush()


def test_external_id_uniqueness_is_scoped_to_source(session: Session) -> None:
    conversation(session, external_id="transcript-1")
    session.add(Conversation(source="fixture", external_id="transcript-1"))
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()

    conversation(session, source="other-source", external_id="transcript-1")


def test_ruleset_name_and_version_are_unique(session: Session) -> None:
    ruleset(session)
    session.add(Ruleset(name="baseline", version=1))
    with pytest.raises(IntegrityError):
        session.flush()


def test_published_ruleset_is_immutable_but_draft_can_be_published(session: Session) -> None:
    item = ruleset(session)
    item.status = "published"
    item.published_at = datetime.now(UTC)
    session.flush()

    item.rules_json = {"changed": True}
    with pytest.raises(ValueError, match="immutable"):
        session.flush()
    session.rollback()


def test_audit_relationship_and_only_one_completion_event(session: Session) -> None:
    result = evaluation(session, conversation(session), ruleset(session))
    first = EvaluationAudit(evaluation=result, event_type="completed")
    session.add(first)
    session.flush()
    session.add(EvaluationAudit(evaluation=result, event_type="completed"))
    with pytest.raises(IntegrityError):
        session.flush()


def test_evaluation_status_and_foreign_keys_are_constrained(session: Session) -> None:
    source = conversation(session)
    rule_set = ruleset(session)
    invalid = Evaluation(
        conversation=source,
        ruleset=rule_set,
        status="unknown",
        pipeline_version="test-1",
    )
    session.add(invalid)
    with pytest.raises(IntegrityError):
        session.flush()


def test_accepted_ingestion_must_reference_a_conversation(session: Session) -> None:
    session.add(
        IngestionRecord(
            source="fixture",
            idempotency_key="accepted-without-conversation",
            payload_hash="hash-accepted",
            status="accepted",
        )
    )
    with pytest.raises(IntegrityError):
        session.flush()


def test_ingestion_idempotency_key_is_unique_per_source(session: Session) -> None:
    source = conversation(session)
    session.add(
        IngestionRecord(
            source="fixture",
            idempotency_key="same-request",
            payload_hash="first-payload",
            conversation=source,
            status="accepted",
        )
    )
    session.flush()
    session.add(
        IngestionRecord(
            source="fixture",
            idempotency_key="same-request",
            payload_hash="different-payload",
            status="received",
        )
    )
    with pytest.raises(IntegrityError):
        session.flush()


def test_timestamps_are_utc_aware_on_insert(session: Session) -> None:
    source = conversation(session)
    assert source.created_at.tzinfo == UTC
    assert source.ingested_at.utcoffset().total_seconds() == 0
