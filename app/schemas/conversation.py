from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


IngestedSpeaker = Literal["customer", "user", "caller", "human", "agent", "assistant", "bot"]


class ConversationTurnCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_index: int = Field(ge=0, strict=True)
    speaker: IngestedSpeaker
    text: str = Field(min_length=1, max_length=10_000)
    timestamp: datetime | None = None
    metadata: dict[str, Any] | None = None

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Turn text must contain non-whitespace characters.")
        return value

    @field_validator("timestamp")
    @classmethod
    def timestamp_as_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class ConversationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    external_id: str | None = Field(default=None, max_length=255)
    source: str = Field(min_length=1, max_length=100)
    metadata: dict[str, Any] | None = None
    turns: list[ConversationTurnCreate] = Field(min_length=1, max_length=500)

    @field_validator("source")
    @classmethod
    def source_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Source must not be blank.")
        return value

    @field_validator("external_id")
    @classmethod
    def normalize_external_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("external_id must not be blank when supplied.")
        return value

    @model_validator(mode="after")
    def indices_must_be_unique(self) -> ConversationCreateRequest:
        indices = [turn.turn_index for turn in self.turns]
        if len(indices) != len(set(indices)):
            raise ValueError("Turn indices must be unique.")
        return self


class ConversationTurnResponse(BaseModel):
    id: UUID
    turn_index: int
    speaker: str
    text: str
    timestamp: datetime | None
    metadata: dict[str, Any]

    @field_validator("timestamp")
    @classmethod
    def response_timestamp_as_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class ConversationSummaryResponse(BaseModel):
    id: UUID
    external_id: str | None
    source: str
    created_at: datetime
    turn_count: int

    @field_validator("created_at")
    @classmethod
    def response_created_at_as_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class ConversationPageResponse(BaseModel):
    items: list[ConversationSummaryResponse]
    next_cursor: UUID | None


class ConversationDetailResponse(BaseModel):
    id: UUID
    external_id: str | None
    source: str
    metadata: dict[str, Any]
    created_at: datetime
    ingested_at: datetime
    turns: list[ConversationTurnResponse]

    @field_validator("created_at", "ingested_at")
    @classmethod
    def response_timestamps_as_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
