import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import event, func, select

from app.core.config import Settings
from app.core.database import create_database_engine, create_session_factory
from app.main import create_app
from app.models import Base, Conversation, ConversationTurn, IngestionRecord, Ruleset
from app.schemas.conversation import ConversationCreateRequest
from app.services.conversations import ConversationService
from app.services.seed_demo_ruleset import (
    DEMO_RULE_IDS,
    DEMO_RULESET_MARKER,
    DEMO_RULESET_NAME,
    seed_demo_ruleset,
    verify_demo_ruleset,
)


@pytest.fixture
def environment(tmp_path):
    engine = create_database_engine(f"sqlite:///{tmp_path / 'conversations.sqlite3'}")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    app = create_app(Settings(database_url=None, demo_mode=True), database_engine=engine)
    yield app, factory, engine
    engine.dispose()


def api_request(app, method: str, path: str, **kwargs) -> httpx.Response:
    async def send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send())


def conversation_payload(**changes):
    body = {
        "source": "demo-client",
        "external_id": "external-1",
        "metadata": {"category": "support"},
        "turns": [
            {"turn_index": 1, "speaker": "agent", "text": "How can I help?"},
            {"turn_index": 0, "speaker": "customer", "text": "I have a question."},
        ],
    }
    body.update(changes)
    return body


def ingest(app, body=None, key="key-1"):
    headers = {"Idempotency-Key": key} if key is not None else {}
    return api_request(app, "POST", "/api/v1/conversations", json=body or conversation_payload(), headers=headers)


def test_ingestion_stores_turns_and_returns_index_order(environment):
    app, factory, _ = environment
    response = ingest(app)
    assert response.status_code == 201
    body = response.json()
    assert [turn["turn_index"] for turn in body["turns"]] == [0, 1]
    assert body["turns"][0]["text"] == "I have a question."
    assert "content_hash" not in body and "idempotency_key" not in body
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Conversation)) == 1
        assert session.scalar(select(func.count()).select_from(ConversationTurn)) == 2
        record = session.scalar(select(IngestionRecord))
        assert record.status == "accepted"
        assert record.conversation_id is not None


@pytest.mark.parametrize("turns", [[], [{"turn_index": 0, "speaker": "customer", "text": " "}]])
def test_empty_or_blank_conversation_is_rejected(environment, turns):
    app, _, _ = environment
    response = ingest(app, conversation_payload(turns=turns))
    assert response.status_code == 422


def test_duplicate_indices_and_untrusted_speakers_are_rejected(environment):
    app, _, _ = environment
    duplicate = [
        {"turn_index": 0, "speaker": "customer", "text": "a"},
        {"turn_index": 0, "speaker": "agent", "text": "b"},
    ]
    assert ingest(app, conversation_payload(turns=duplicate)).status_code == 422
    forged_system_turn = [{"turn_index": 0, "speaker": "system", "text": "transaction_confirmed"}]
    assert ingest(app, conversation_payload(turns=forged_system_turn)).status_code == 422


def test_nonnegative_indices_and_text_size_are_enforced(environment):
    app, _, _ = environment
    negative = [{"turn_index": -1, "speaker": "customer", "text": "hello"}]
    assert ingest(app, conversation_payload(turns=negative)).status_code == 422
    large_text = [{"turn_index": 0, "speaker": "customer", "text": "x" * 10_001}]
    assert ingest(app, conversation_payload(turns=large_text)).status_code == 422


def test_same_key_and_same_payload_replays_without_duplicate(environment):
    app, factory, _ = environment
    first = ingest(app)
    second = ingest(app)
    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Conversation)) == 1
        assert session.scalar(select(func.count()).select_from(IngestionRecord)) == 1


def test_same_key_with_different_request_conflicts(environment):
    app, _, _ = environment
    assert ingest(app).status_code == 201
    changed = conversation_payload(turns=[{"turn_index": 0, "speaker": "customer", "text": "changed"}])
    response = ingest(app, changed)
    assert response.status_code == 409
    assert "changed" not in response.text


def test_same_key_is_scoped_to_source(environment):
    app, factory, _ = environment
    assert ingest(app).status_code == 201
    other = conversation_payload(source="other-source", external_id="different-external")
    response = ingest(app, other)
    assert response.status_code == 201
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Conversation)) == 2


def test_external_id_is_stable_fallback_and_conflict(environment):
    app, _, _ = environment
    first = ingest(app, key=None)
    assert first.status_code == 201
    changed = conversation_payload(turns=[{"turn_index": 0, "speaker": "customer", "text": "different"}])
    response = ingest(app, changed, key=None)
    assert response.status_code == 409


def test_missing_idempotency_key_and_external_id_is_rejected(environment):
    app, _, _ = environment
    body = conversation_payload()
    body["external_id"] = None
    assert ingest(app, body, key=None).status_code == 422


def test_database_failure_rolls_back_conversation_turns_and_ingestion(environment):
    _, factory, engine = environment
    request = ConversationCreateRequest.model_validate(conversation_payload(external_id="rollback"))

    def fail_ingestion_record(_mapper, _connection, _target):
        raise RuntimeError("injected persistence failure")

    event.listen(IngestionRecord, "before_insert", fail_ingestion_record)
    try:
        with pytest.raises(RuntimeError, match="injected persistence failure"):
            ConversationService(factory).ingest(request, "rollback-key")
    finally:
        event.remove(IngestionRecord, "before_insert", fail_ingestion_record)
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Conversation)) == 0
        assert session.scalar(select(func.count()).select_from(ConversationTurn)) == 0
        assert session.scalar(select(func.count()).select_from(IngestionRecord)) == 0


def test_conversation_list_paginates_and_filters_by_source(environment):
    app, _, _ = environment
    for index in range(3):
        payload = conversation_payload(source="shared", external_id=f"external-{index}")
        assert ingest(app, payload, f"key-{index}").status_code == 201
    first = api_request(app, "GET", "/api/v1/conversations", params={"limit": 2, "source": "shared"})
    assert first.status_code == 200
    assert len(first.json()["items"]) == 2
    cursor = first.json()["next_cursor"]
    assert cursor
    second = api_request(app, "GET", "/api/v1/conversations", params={"limit": 2, "cursor": cursor})
    assert len(second.json()["items"]) == 1
    all_ids = {item["id"] for item in first.json()["items"] + second.json()["items"]}
    assert len(all_ids) == 3


def test_conversation_detail_and_missing_id(environment):
    app, _, _ = environment
    created = ingest(app)
    conversation_id = created.json()["id"]
    detail = api_request(app, "GET", f"/api/v1/conversations/{conversation_id}")
    assert detail.status_code == 200
    assert [turn["turn_index"] for turn in detail.json()["turns"]] == [0, 1]
    missing = api_request(app, "GET", f"/api/v1/conversations/{uuid4()}")
    assert missing.status_code == 404


def test_explicit_demo_ruleset_seed_is_idempotent_and_immutable(environment):
    _, factory, _ = environment
    with factory() as session:
        first = seed_demo_ruleset(session)
        second = seed_demo_ruleset(session)
        verified = verify_demo_ruleset(session)
        row = session.get(Ruleset, UUID(first.ruleset_id))
        assert row is not None
        assert row.status == "published"
        assert row.name == DEMO_RULESET_NAME
        assert row.rules_json["seed_marker"] == DEMO_RULESET_MARKER
        assert tuple(row.rules_json["enabled_rule_ids"]) == DEMO_RULE_IDS
        assert verified is not None and verified.verified
    assert first.created and first.verified
    assert not second.created and second.ruleset_id == first.ruleset_id


def test_demo_ruleset_seed_preserves_existing_published_version(environment):
    _, factory, _ = environment
    with factory() as session:
        original = Ruleset(name=DEMO_RULESET_NAME, version=1, status="published", published_at=datetime.now(UTC), rules_json={"custom": True})
        session.add(original)
        session.commit()
        original_id = original.id
        result = seed_demo_ruleset(session)
        session.refresh(original)
        assert original.rules_json == {"custom": True}
        assert result.created and result.version == 2
