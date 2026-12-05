from uuid import UUID

from fastapi import APIRouter, Body, HTTPException, Request, status

from app.schemas.evaluation import EvaluationResponse, EvaluationStartRequest
from app.services.evaluation import (
    ConversationNotFound,
    EvaluationNotFound,
    EvaluationPersistenceError,
    EvaluationService,
    InvalidConversation,
    InvalidRulesetConfiguration,
    NoApplicableRuleset,
    RulesetNotApplicable,
    RulesetNotFound,
    RulesetNotPublished,
)

router = APIRouter(prefix="/api/v1", tags=["evaluations"])


def _service(request: Request) -> EvaluationService:
    session_factory = request.app.state.session_factory
    if session_factory is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    return EvaluationService(session_factory)


@router.post(
    "/conversations/{conversation_id}/evaluations",
    response_model=EvaluationResponse,
    status_code=status.HTTP_201_CREATED,
)
def start_conversation_evaluation(
    conversation_id: UUID,
    request: Request,
    body: EvaluationStartRequest | None = Body(default=None),
) -> EvaluationResponse:
    service = _service(request)
    try:
        return service.evaluate(conversation_id, body.ruleset_id if body else None)
    except ConversationNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RulesetNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RulesetNotPublished as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except NoApplicableRuleset as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RulesetNotApplicable as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (InvalidRulesetConfiguration, InvalidConversation) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except EvaluationPersistenceError as exc:
        raise HTTPException(status_code=500, detail="Evaluation state could not be persisted.") from exc


@router.get(
    "/evaluations/{evaluation_id}",
    response_model=EvaluationResponse,
)
def get_evaluation(evaluation_id: UUID, request: Request) -> EvaluationResponse:
    try:
        return _service(request).get(evaluation_id)
    except EvaluationNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except EvaluationPersistenceError as exc:
        raise HTTPException(status_code=500, detail="Evaluation record is inconsistent.") from exc
