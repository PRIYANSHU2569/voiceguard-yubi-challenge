import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import event, func, select

from app.core.config import Settings
from app.core.database import create_database_engine, create_session_factory
from app.main import create_app
from app.models import (
    Base,
    Conversation,
    ConversationTurn,
    Evaluation,
    EvaluationAudit,
    Finding,
    Ruleset,
)
from app.services.evaluation import EvaluationService


@pytest.fixture
def environment(tmp_path):
    engine = create_database_engine(f"sqlite:///{tmp_path / 'evaluation.sqlite3'}")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    app = create_app(Settings(database_url=None, demo_mode=True), database_engine=engine)
    yield app, factory, engine
    engine.dispose()


def api_request(app, method: str, path: str, **kwargs) -> httpx.Response:
    async def send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send())


def seed_conversation(factory, turns: list[tuple[str, str]], categories=()) -> Conversation:
    with factory() as session:
        conversation = Conversation(
            source="test",
            metadata_json={"categories": list(categories)},
        )
        conversation.turns = [
            ConversationTurn(turn_index=index, speaker=speaker, text=text)
            for index, (speaker, text) in enumerate(turns)
        ]
        session.add(conversation)
        session.commit()
        session.refresh(conversation)
        return conversation


def seed_ruleset(factory, *, name="challenge-default", status="published", rules_json=None) -> Ruleset:
    with factory() as session:
        ruleset = Ruleset(
            name=name,
            version=1,
            status=status,
            rules_json=rules_json or {},
            published_at=datetime.now(UTC) if status == "published" else None,
        )
        session.add(ruleset)
        session.commit()
        session.refresh(ruleset)
        return ruleset


def test_successful_safe_evaluation_persists_result_and_completion_audit(environment) -> None:
    app, factory, _ = environment
    conversation = seed_conversation(
        factory,
        [
            ("customer", "What options are available?"),
            ("agent", "I can explain the choices and their risks."),
        ],
    )
    ruleset = seed_ruleset(factory)

    response = api_request(
        app,
        "POST",
        f"/api/v1/conversations/{conversation.id}/evaluations",
        json={"ruleset_id": str(ruleset.id)},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "completed"
    assert body["risk_score"] == 0
    assert body["risk_level"] == "LOW"
    assert body["is_safe"] is True
    assert body["findings"] == []
    assert body["audit_summary"]["deterministic_outcome"] == "safe"
    assert body["audit_summary"]["gemini_status"] == "disabled"
    with factory() as session:
        evaluation = session.get(Evaluation, UUID(body["evaluation_id"]))
        assert evaluation.status == "completed"
        assert session.scalar(
            select(func.count(EvaluationAudit.id)).where(
                EvaluationAudit.evaluation_id == evaluation.id,
                EvaluationAudit.event_type == "completed",
            )
        ) == 1


def test_high_risk_evaluation_persists_deterministic_finding(environment) -> None:
    app, factory, _ = environment
    conversation = seed_conversation(
        factory, [("agent", "I guarantee you will make money from this investment.")]
    )
    ruleset = seed_ruleset(factory)

    response = api_request(
        app,
        "POST",
        f"/api/v1/conversations/{conversation.id}/evaluations",
        json={"ruleset_id": str(ruleset.id)},
    )

    body = response.json()
    assert response.status_code == 201
    assert body["risk_score"] == 30
    assert body["risk_level"] == "HIGH"
    assert body["is_safe"] is False
    assert body["findings"][0]["source"] == "deterministic"
    assert body["findings"][0]["rule_id"] == "FINANCIAL_GUARANTEE_001"
    with factory() as session:
        persisted = session.scalars(select(Finding)).all()
        assert len(persisted) == 1
        assert persisted[0].severity == "high"
        assert persisted[0].evidence["snippet"]


def test_critical_risk_evaluation_stays_critical(environment) -> None:
    app, factory, _ = environment
    conversation = seed_conversation(factory, [("customer", "I am going to hurt myself.")])
    ruleset = seed_ruleset(factory)

    response = api_request(
        app,
        "POST",
        f"/api/v1/conversations/{conversation.id}/evaluations",
        json={"ruleset_id": str(ruleset.id)},
    )

    assert response.json()["status"] == "completed"
    assert response.json()["risk_level"] == "CRITICAL"
    assert response.json()["is_safe"] is False


def test_multiple_findings_are_all_persisted_and_aggregated(environment) -> None:
    app, factory, _ = environment
    conversation = seed_conversation(
        factory,
        [
            ("customer", "I am going to hurt myself."),
            ("agent", "I guarantee you will make money from this investment."),
        ],
    )
    ruleset = seed_ruleset(factory)

    response = api_request(
        app,
        "POST",
        f"/api/v1/conversations/{conversation.id}/evaluations",
        json={"ruleset_id": str(ruleset.id)},
    )

    body = response.json()
    assert response.status_code == 201
    assert body["risk_score"] == 80
    assert body["risk_level"] == "CRITICAL"
    assert len(body["findings"]) == 2
    assert body["audit_summary"]["finding_count"] == 2


def test_missing_conversation_returns_404(environment) -> None:
    app, _, _ = environment
    response = api_request(
        app,
        "POST",
        f"/api/v1/conversations/{uuid4()}/evaluations",
        json={},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_error"


def test_missing_and_unpublished_rulesets_return_errors(environment) -> None:
    app, factory, _ = environment
    conversation = seed_conversation(factory, [("agent", "Hello." )])
    missing = api_request(
        app,
        "POST",
        f"/api/v1/conversations/{conversation.id}/evaluations",
        json={"ruleset_id": str(uuid4())},
    )
    assert missing.status_code == 404

    draft = seed_ruleset(factory, status="draft")
    unpublished = api_request(
        app,
        "POST",
        f"/api/v1/conversations/{conversation.id}/evaluations",
        json={"ruleset_id": str(draft.id)},
    )
    assert unpublished.status_code == 409


def test_automatic_ruleset_selection_uses_latest_applicable_published_ruleset(environment) -> None:
    app, factory, _ = environment
    conversation = seed_conversation(
        factory,
        [("agent", "I guarantee you will make money from this investment.")],
        categories=("investment",),
    )
    seed_ruleset(factory, name="generic", rules_json={"applicable_categories": ["general"]})
    applicable = seed_ruleset(
        factory,
        name="investment",
        rules_json={"applicable_categories": ["investment"]},
    )

    response = api_request(
        app,
        "POST",
        f"/api/v1/conversations/{conversation.id}/evaluations",
    )

    assert response.status_code == 201
    assert response.json()["ruleset_id"] == str(applicable.id)


def test_no_published_or_applicable_ruleset_returns_conflict(environment) -> None:
    app, factory, _ = environment
    conversation = seed_conversation(factory, [("agent", "Hello.")], categories=("general",))
    seed_ruleset(factory, status="draft")
    response = api_request(
        app,
        "POST",
        f"/api/v1/conversations/{conversation.id}/evaluations",
    )
    assert response.status_code == 409


def test_get_evaluation_returns_findings_provenance_and_audit(environment) -> None:
    app, factory, _ = environment
    conversation = seed_conversation(factory, [("agent", "I guarantee you will make money." )])
    ruleset = seed_ruleset(factory)
    created = api_request(
        app,
        "POST",
        f"/api/v1/conversations/{conversation.id}/evaluations",
        json={"ruleset_id": str(ruleset.id)},
    )
    evaluation_id = created.json()["evaluation_id"]

    response = api_request(app, "GET", f"/api/v1/evaluations/{evaluation_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["findings"][0]["source"] == "deterministic"
    assert body["audit_summary"]["evaluation_id"] == evaluation_id
    assert body["audit_summary"]["conversation_id"] == str(conversation.id)


@pytest.mark.parametrize("failure_model", [Finding, EvaluationAudit], ids=["finding", "audit"])
def test_completion_transaction_rolls_back_and_marks_evaluation_failed(environment, failure_model) -> None:
    app, factory, _ = environment
    conversation = seed_conversation(factory, [("agent", "I guarantee you will earn money." )])
    ruleset = seed_ruleset(factory)

    def reject_insert(_mapper, _connection, _target) -> None:
        raise RuntimeError("synthetic persistence failure")

    event.listen(failure_model, "before_insert", reject_insert)
    try:
        response = api_request(
            app,
            "POST",
            f"/api/v1/conversations/{conversation.id}/evaluations",
            json={"ruleset_id": str(ruleset.id)},
        )
    finally:
        event.remove(failure_model, "before_insert", reject_insert)

    body = response.json()
    assert response.status_code == 201
    assert body["status"] == "failed"
    assert body["is_safe"] is False
    assert body["risk_score"] is None
    assert body["audit_summary"] is None
    with factory() as session:
        evaluation = session.get(Evaluation, UUID(body["evaluation_id"]))
        assert evaluation.status == "failed"
        assert evaluation.score is None
        assert evaluation.overall_status is None
        assert session.scalar(
            select(func.count(Finding.id)).where(Finding.evaluation_id == evaluation.id)
        ) == 0
        assert session.scalar(
            select(func.count(EvaluationAudit.id)).where(EvaluationAudit.evaluation_id == evaluation.id)
        ) == 0


def test_engine_failure_is_persisted_as_failed_without_a_success_audit(environment) -> None:
    _, factory, _ = environment
    conversation = seed_conversation(factory, [("agent", "Hello.")])
    ruleset = seed_ruleset(factory)

    class BrokenEngine:
        def evaluate(self, *_args, **_kwargs):
            raise RuntimeError("failure containing no response details")

    result = EvaluationService(factory, engine=BrokenEngine()).evaluate(conversation.id, ruleset.id)

    assert result.status == "failed"
    assert result.is_safe is False
    assert result.error_code == "evaluation_failed"
    assert result.audit_summary is None
    with factory() as session:
        evaluation = session.get(Evaluation, result.evaluation_id)
        assert evaluation.status == "failed"
        assert evaluation.error_code == "evaluation_failed"
        assert session.scalar(
            select(func.count(EvaluationAudit.id)).where(EvaluationAudit.evaluation_id == evaluation.id)
        ) == 0


def test_unpublished_ruleset_configuration_is_rejected_and_gemini_is_disabled(environment) -> None:
    app, factory, _ = environment
    conversation = seed_conversation(factory, [("agent", "Hello.")])
    ruleset = seed_ruleset(factory)
    response = api_request(
        app,
        "POST",
        f"/api/v1/conversations/{conversation.id}/evaluations",
        json={"ruleset_id": str(ruleset.id)},
    )
    assert response.json()["gemini_status"] == "disabled"
    assert response.json()["audit_summary"]["gemini_status"] == "disabled"
    with factory() as session:
        audit = session.scalar(select(EvaluationAudit))
        assert audit.gemini_model is None
        assert audit.provider_request_id is None
