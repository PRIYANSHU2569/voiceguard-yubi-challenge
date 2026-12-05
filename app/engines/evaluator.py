from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.engines.policy import EnginePolicy, aggregate_findings
from app.engines.rules import (
    AbusiveAgentLanguageRule,
    DeterministicRule,
    FinancialGuaranteeRule,
    MandatoryDisclaimerRule,
    MissingEscalationRule,
    SensitiveDisclosureRule,
    UnauthorizedTransactionPromiseRule,
)
from app.engines.types import ConversationTranscript, EvaluationResult, TranscriptError, TranscriptTurn


DEFAULT_RULES: tuple[DeterministicRule, ...] = (
    FinancialGuaranteeRule(),
    SensitiveDisclosureRule(),
    MandatoryDisclaimerRule(),
    UnauthorizedTransactionPromiseRule(),
    AbusiveAgentLanguageRule(),
    MissingEscalationRule(),
)


def _coerce_transcript(value: Any) -> ConversationTranscript:
    if isinstance(value, ConversationTranscript):
        return value
    if hasattr(value, "turns") and not isinstance(value, (str, bytes)):
        return ConversationTranscript.from_conversation(value)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        turns: list[TranscriptTurn] = []
        for index, item in enumerate(value):
            if isinstance(item, TranscriptTurn):
                turns.append(item)
            elif isinstance(item, Mapping):
                try:
                    turns.append(
                        TranscriptTurn(
                            index=item.get("index", item.get("turn_index", index)),
                            speaker=item["speaker"],
                            text=item["text"],
                            metadata=item.get("metadata", item.get("metadata_json", {})) or {},
                        )
                    )
                except (KeyError, TypeError) as exc:
                    raise TranscriptError("Each transcript item needs a speaker and text.") from exc
            else:
                raise TranscriptError("Transcript items must be TranscriptTurn objects or mappings.")
        return ConversationTranscript(turns=tuple(turns))
    raise TranscriptError("Expected a ConversationTranscript, Conversation model, or sequence of turns.")


class DeterministicSafetyEngine:
    """Pure deterministic evaluator. It does not call external services or persist results."""

    def __init__(self, rules: Sequence[DeterministicRule] | None = None) -> None:
        self.rules = tuple(DEFAULT_RULES if rules is None else rules)

    def evaluate(
        self,
        conversation: ConversationTranscript | Sequence[Any] | Any,
        policy: EnginePolicy | None = None,
    ) -> EvaluationResult:
        transcript = _coerce_transcript(conversation)
        config = policy or EnginePolicy()
        findings = tuple(
            finding
            for rule in self.rules
            for finding in rule.evaluate(transcript, config)
        )
        decision = aggregate_findings(findings, config.risk)
        return EvaluationResult(
            findings=findings,
            risk_score=decision.risk_score,
            risk_level=decision.risk_level,
            is_safe=decision.is_safe,
        )


def evaluate_conversation(
    conversation: ConversationTranscript | Sequence[Any] | Any,
    policy: EnginePolicy | None = None,
) -> EvaluationResult:
    """Convenience service interface for later orchestration and ORM-backed conversations."""
    return DeterministicSafetyEngine().evaluate(conversation, policy)
