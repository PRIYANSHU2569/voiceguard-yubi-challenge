from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload, sessionmaker

from app.models import Conversation, ConversationTurn, IngestionRecord
from app.models.base import utc_now
from app.schemas.conversation import (
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationPageResponse,
    ConversationSummaryResponse,
    ConversationTurnResponse,
)

MAX_CANONICAL_REQUEST_BYTES = 1_048_576


class ConversationServiceError(Exception):
    pass


class MissingIdempotencyKey(ConversationServiceError):
    pass


class IdempotencyConflict(ConversationServiceError):
    pass


class ExternalIdConflict(ConversationServiceError):
    pass


class ConversationNotFound(ConversationServiceError):
    pass


class InvalidConversationCursor(ConversationServiceError):
    pass


class ConversationTooLarge(ConversationServiceError):
    pass


class IngestionPersistenceError(ConversationServiceError):
    pass


@dataclass(frozen=True)
class IngestionOutcome:
    conversation: ConversationDetailResponse
    replayed: bool


def _canonical_payload_hash(request: ConversationCreateRequest) -> str:
    payload: dict[str, Any] = {
        "source": request.source,
        "external_id": request.external_id,
        "metadata": request.metadata or {},
        "turns": [
            {
                "turn_index": turn.turn_index,
                "speaker": turn.speaker,
                "text": turn.text,
                "timestamp": turn.timestamp.isoformat() if turn.timestamp else None,
                "metadata": turn.metadata or {},
            }
            for turn in sorted(request.turns, key=lambda item: item.turn_index)
        ],
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_CANONICAL_REQUEST_BYTES:
        raise ConversationTooLarge("Conversation request exceeds the 1 MiB limit.")
    return hashlib.sha256(encoded).hexdigest()


def _detail(conversation: Conversation) -> ConversationDetailResponse:
    return ConversationDetailResponse(
        id=conversation.id,
        external_id=conversation.external_id,
        source=conversation.source,
        metadata=conversation.metadata_json or {},
        created_at=conversation.created_at,
        ingested_at=conversation.ingested_at,
        turns=[
            ConversationTurnResponse(
                id=turn.id,
                turn_index=turn.turn_index,
                speaker=turn.speaker,
                text=turn.text,
                timestamp=turn.timestamp,
                metadata=turn.metadata_json or {},
            )
            for turn in sorted(conversation.turns, key=lambda item: item.turn_index)
        ],
    )


class ConversationService:
    def __init__(self, session_factory: sessionmaker):
        self.session_factory = session_factory

    def ingest(self, request: ConversationCreateRequest, idempotency_key: str | None) -> IngestionOutcome:
        key = (idempotency_key or request.external_id or "").strip()
        if not key:
            raise MissingIdempotencyKey("Provide Idempotency-Key or external_id for retry-safe ingestion.")
        if len(key) > 255:
            raise MissingIdempotencyKey("Idempotency key must be at most 255 characters.")
        payload_hash = _canonical_payload_hash(request)
        prior = self._existing(request.source, key)
        if prior is not None:
            return self._resolve_existing(prior, payload_hash)

        conversation_id = None
        try:
            with self.session_factory() as session:
                with session.begin():
                    conversation = Conversation(
                        source=request.source,
                        external_id=request.external_id,
                        idempotency_key=key,
                        content_hash=payload_hash,
                        metadata_json=request.metadata or {},
                    )
                    conversation.turns = [
                        ConversationTurn(
                            turn_index=turn.turn_index,
                            speaker=turn.speaker,
                            text=turn.text,
                            timestamp=turn.timestamp,
                            metadata_json=turn.metadata or {},
                        )
                        for turn in sorted(request.turns, key=lambda item: item.turn_index)
                    ]
                    session.add(conversation)
                    session.flush()
                    conversation_id = conversation.id
                    session.add(
                        IngestionRecord(
                            source=request.source,
                            idempotency_key=key,
                            payload_hash=payload_hash,
                            conversation_id=conversation.id,
                            status="accepted",
                            completed_at=utc_now(),
                        )
                    )
                    session.flush()
        except IntegrityError:
            # The whole transaction has been rolled back. Resolve an already committed
            # idempotency winner; report unrelated uniqueness conflicts without leaking data.
            prior = self._existing(request.source, key)
            if prior is not None:
                return self._resolve_existing(prior, payload_hash)
            if request.external_id:
                with self.session_factory() as session:
                    collision = session.scalar(
                        select(Conversation.id).where(
                            Conversation.source == request.source,
                            Conversation.external_id == request.external_id,
                        )
                    )
                if collision is not None:
                    raise ExternalIdConflict("A conversation with this source and external_id already exists.")
            raise IngestionPersistenceError("Conversation could not be persisted.")

        if conversation_id is None:
            raise IngestionPersistenceError("Conversation could not be persisted.")
        return IngestionOutcome(self.get(conversation_id), False)

    def _existing(self, source: str, key: str) -> tuple[IngestionRecord, Conversation] | None:
        with self.session_factory() as session:
            row = session.execute(
                select(IngestionRecord, Conversation)
                .join(Conversation, IngestionRecord.conversation_id == Conversation.id)
                .where(IngestionRecord.source == source, IngestionRecord.idempotency_key == key)
            ).first()
            if row is None:
                return None
            record, conversation = row
            # Detach-safe values are used after this session closes.
            session.expunge(record)
            session.expunge(conversation)
            return record, conversation

    def _resolve_existing(
        self, existing: tuple[IngestionRecord, Conversation], payload_hash: str
    ) -> IngestionOutcome:
        record, conversation = existing
        if record.payload_hash != payload_hash:
            raise IdempotencyConflict("Idempotency-Key was already used with a different request.")
        if record.status != "accepted" or record.conversation_id is None:
            raise IngestionPersistenceError("The prior ingestion did not complete successfully.")
        return IngestionOutcome(self.get(record.conversation_id), True)

    def get(self, conversation_id: UUID) -> ConversationDetailResponse:
        with self.session_factory() as session:
            conversation = session.scalar(
                select(Conversation)
                .options(selectinload(Conversation.turns))
                .where(Conversation.id == conversation_id)
            )
            if conversation is None:
                raise ConversationNotFound("Conversation not found.")
            return _detail(conversation)

    def list(self, limit: int, cursor: UUID | None = None, source: str | None = None) -> ConversationPageResponse:
        turn_count = (
            select(func.count(ConversationTurn.id))
            .where(ConversationTurn.conversation_id == Conversation.id)
            .correlate(Conversation)
            .scalar_subquery()
        )
        with self.session_factory() as session:
            query = select(Conversation, turn_count.label("turn_count"))
            if source:
                query = query.where(Conversation.source == source)
            if cursor is not None:
                cursor_row = session.execute(
                    select(Conversation.created_at, Conversation.id).where(Conversation.id == cursor)
                ).first()
                if cursor_row is None:
                    raise InvalidConversationCursor("Cursor does not identify an available conversation.")
                cursor_created_at, cursor_id = cursor_row
                query = query.where(
                    or_(
                        Conversation.created_at < cursor_created_at,
                        and_(Conversation.created_at == cursor_created_at, Conversation.id < cursor_id),
                    )
                )
            rows = session.execute(
                query.order_by(Conversation.created_at.desc(), Conversation.id.desc()).limit(limit + 1)
            ).all()
            has_more = len(rows) > limit
            rows = rows[:limit]
            items = [
                ConversationSummaryResponse(
                    id=conversation.id,
                    external_id=conversation.external_id,
                    source=conversation.source,
                    created_at=conversation.created_at,
                    turn_count=count,
                )
                for conversation, count in rows
            ]
            return ConversationPageResponse(items=items, next_cursor=items[-1].id if has_more and items else None)
