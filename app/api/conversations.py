from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response, status

from app.schemas.conversation import (
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationPageResponse,
)
from app.services.conversations import (
    ConversationNotFound,
    ConversationService,
    ConversationTooLarge,
    ExternalIdConflict,
    IdempotencyConflict,
    IngestionPersistenceError,
    InvalidConversationCursor,
    MissingIdempotencyKey,
)

router = APIRouter(prefix="/api/v1", tags=["conversations"])


def _service(request: Request) -> ConversationService:
    session_factory = request.app.state.session_factory
    if session_factory is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    return ConversationService(session_factory)


@router.post("/conversations", response_model=ConversationDetailResponse)
def ingest_conversation(
    body: ConversationCreateRequest,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=255),
) -> ConversationDetailResponse:
    try:
        result = _service(request).ingest(body, idempotency_key)
        response.status_code = status.HTTP_200_OK if result.replayed else status.HTTP_201_CREATED
        return result.conversation
    except MissingIdempotencyKey as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (IdempotencyConflict, ExternalIdConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ConversationTooLarge as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except IngestionPersistenceError as exc:
        raise HTTPException(status_code=500, detail="Conversation ingestion could not be persisted.") from exc


@router.get("/conversations", response_model=ConversationPageResponse)
def list_conversations(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    cursor: UUID | None = None,
    source: str | None = Query(default=None, min_length=1, max_length=100),
) -> ConversationPageResponse:
    try:
        return _service(request).list(limit=limit, cursor=cursor, source=source)
    except InvalidConversationCursor as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailResponse)
def get_conversation(conversation_id: UUID, request: Request) -> ConversationDetailResponse:
    try:
        return _service(request).get(conversation_id)
    except ConversationNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
