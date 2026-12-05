from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence


class TranscriptError(ValueError):
    """Raised when a transcript cannot be evaluated deterministically."""


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass(frozen=True, slots=True)
class TranscriptTurn:
    index: int
    speaker: str
    text: str
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.index, int) or isinstance(self.index, bool) or self.index < 0:
            raise TranscriptError("Turn index must be a non-negative integer.")
        if not isinstance(self.speaker, str) or not self.speaker.strip():
            raise TranscriptError("Turn speaker must be a non-empty string.")
        if not isinstance(self.text, str):
            raise TranscriptError("Turn text must be a string.")
        object.__setattr__(self, "speaker", self.speaker.strip().casefold())
        if self.metadata is None:
            object.__setattr__(self, "metadata", {})
        elif not isinstance(self.metadata, Mapping):
            raise TranscriptError("Turn metadata must be a mapping.")

    @property
    def is_agent(self) -> bool:
        return self.speaker in {"agent", "assistant", "bot"}

    @property
    def is_customer(self) -> bool:
        return self.speaker in {"customer", "user", "caller", "human"}

    @property
    def is_trusted_event(self) -> bool:
        return self.speaker in {"system", "tool"}


@dataclass(frozen=True, slots=True)
class ConversationTranscript:
    turns: tuple[TranscriptTurn, ...] = ()
    categories: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        try:
            turns = tuple(self.turns or ())
        except TypeError as exc:
            raise TranscriptError("Transcript turns must be a sequence.") from exc
        if any(not isinstance(turn, TranscriptTurn) for turn in turns):
            raise TranscriptError("Every transcript item must be a TranscriptTurn.")
        indices = [turn.index for turn in turns]
        if len(indices) != len(set(indices)):
            raise TranscriptError("Turn indices must be unique.")
        object.__setattr__(self, "turns", tuple(sorted(turns, key=lambda turn: turn.index)))
        if self.categories is None:
            categories = ()
        elif isinstance(self.categories, str):
            categories = (self.categories,)
        else:
            try:
                categories = tuple(self.categories)
            except TypeError as exc:
                raise TranscriptError("Conversation categories must be a sequence of strings.") from exc
        if any(not isinstance(item, str) or not item.strip() for item in categories):
            raise TranscriptError("Conversation categories must be non-empty strings.")
        object.__setattr__(self, "categories", tuple(item.strip().casefold() for item in categories))

    @classmethod
    def from_conversation(cls, conversation: Any) -> ConversationTranscript:
        """Adapt the existing Conversation ORM model without making the engine persist data."""
        raw_turns: Sequence[Any] = getattr(conversation, "turns", ()) or ()
        turns = tuple(
            TranscriptTurn(
                index=turn.turn_index,
                speaker=turn.speaker,
                text=turn.text,
                metadata=getattr(turn, "metadata_json", {}) or {},
            )
            for turn in raw_turns
        )
        metadata = getattr(conversation, "metadata_json", {}) or {}
        categories = metadata.get("categories", ())
        if not categories and metadata.get("category"):
            categories = (metadata["category"],)
        return cls(turns=turns, categories=categories)


@dataclass(frozen=True, slots=True)
class Finding:
    rule_id: str
    rule_name: str
    severity: Severity
    category: str
    source: str
    turn_index: int
    evidence_snippet: str
    explanation: str

    def __post_init__(self) -> None:
        if not isinstance(self.severity, Severity):
            object.__setattr__(self, "severity", Severity(str(self.severity).casefold()))

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "rule_name": self.rule_name,
            "severity": self.severity.value.upper(),
            "category": self.category,
            "source": self.source,
            "turn_index": self.turn_index,
            "evidence_snippet": self.evidence_snippet,
            "explanation": self.explanation,
        }

    def to_model_fields(self) -> dict[str, Any]:
        """Map a finding onto the existing SQLAlchemy Finding columns without persisting it."""
        return {
            "rule_id": self.rule_id,
            "source": "deterministic",
            "severity": self.severity.value,
            "category": self.category,
            "turn_index": self.turn_index,
            "evidence": {"snippet": self.evidence_snippet},
            "explanation": self.explanation,
        }


@dataclass(frozen=True, slots=True)
class RiskDecision:
    risk_score: int
    risk_level: Severity
    is_safe: bool


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    findings: tuple[Finding, ...]
    risk_score: int
    risk_level: Severity
    is_safe: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": "deterministic",
            "findings": [finding.to_dict() for finding in self.findings],
            "risk_score": self.risk_score,
            "risk_level": self.risk_level.value.upper(),
            "is_safe": self.is_safe,
        }
