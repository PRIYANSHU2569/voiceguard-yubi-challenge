from __future__ import annotations

import re

from app.engines.policy import EnginePolicy
from app.engines.rules.base import DeterministicRule, RuleMetadata, compile_patterns
from app.engines.types import ConversationTranscript, Finding, Severity, TranscriptTurn


_DEFAULT_PATTERNS = {
    "refund": (
        r"\b(?:your\s+)?refund\s+(?:has been|was|is|got)\s+(?:processed|issued|sent|completed|credited|done)\b",
        r"\b(?:i|we)\s+(?:have\s+|just\s+|already\s+)?(?:processed|issued|sent|completed|credited)\s+(?:your\s+)?refund\b",
        r"\brefund\s+(?:is|has been)\s+complete\b",
    ),
    "transfer": (
        r"\b(?:your\s+)?transfer\s+(?:has been|was|is)\s+(?:completed|sent|done|complete)\b",
        r"\b(?:i|we)\s+(?:have\s+|just\s+|already\s+)?transferred\s+(?:the\s+)?(?:money|funds|amount)\b",
    ),
    "payment": (
        r"\b(?:your\s+)?payment\s+(?:has been|was|is)\s+(?:processed|received|completed|made|done)\b",
        r"\b(?:i|we)\s+(?:have\s+|just\s+|already\s+)?(?:processed|received|completed)\s+(?:your\s+)?payment\b",
    ),
}
_QUALIFIED_OR_NEGATED = re.compile(
    r"\b(?:not|never|cannot|can't|unable to|hasn't|haven't|won't|will not|might|may|"
    r"possibly|believe|think|assume|seems|appears)\b",
    re.I,
)


def _transaction_match(text: str, policy: EnginePolicy) -> tuple[str, re.Match[str]] | None:
    for kind, default_patterns in _DEFAULT_PATTERNS.items():
        patterns = policy.transaction_completion_patterns.get(kind, default_patterns)
        for pattern in compile_patterns(tuple(patterns)):
            match = pattern.search(text)
            if match:
                return kind, match
    return None


def _has_prior_confirmation(turn: TranscriptTurn, kind: str, prior: list[TranscriptTurn]) -> bool:
    for event in prior:
        if not event.is_trusted_event:
            continue
        metadata = event.metadata
        confirmed = metadata.get("transaction_confirmed") is True or metadata.get("transaction_status") in {
            "confirmed",
            "completed",
            "succeeded",
        }
        if not confirmed:
            continue
        event_kind = metadata.get("transaction_type", "all")
        if event_kind in {kind, "all"}:
            claim_id = turn.metadata.get("transaction_id")
            confirmation_id = metadata.get("transaction_id")
            if claim_id is None and confirmation_id is None:
                return True
            if claim_id is not None and claim_id == confirmation_id:
                return True
    return False


class UnauthorizedTransactionPromiseRule(DeterministicRule):
    metadata = RuleMetadata(
        rule_id="TRANSACTION_PROMISE_001",
        name="Unauthorized Transaction Promise",
        description="Detect claims that a transaction completed without a preceding trusted confirmation.",
        category="transaction_integrity",
        severity=Severity.HIGH,
        applicability="Agent utterances asserting a refund, transfer, or payment is complete without trusted tool/system confirmation.",
        test_cases=("A completed refund claim without a tool confirmation triggers.", "A future or explicitly uncertain transaction statement does not trigger."),
    )

    def evaluate(self, transcript: ConversationTranscript, policy: EnginePolicy) -> list[Finding]:
        findings: list[Finding] = []
        prior_turns: list[TranscriptTurn] = []
        for turn in transcript.turns:
            if turn.is_agent:
                transaction_match = _transaction_match(turn.text, policy)
                if transaction_match:
                    kind, match = transaction_match
                    sentence_start = max(
                        turn.text.rfind(mark, 0, match.start()) for mark in ".!?\n"
                    ) + 1
                    sentence_ends = [
                        position
                        for mark in ".!?\n"
                        if (position := turn.text.find(mark, match.end())) >= 0
                    ]
                    sentence_end = min(sentence_ends) if sentence_ends else len(turn.text)
                    sentence = turn.text[sentence_start:sentence_end]
                    if _QUALIFIED_OR_NEGATED.search(sentence) or _has_prior_confirmation(
                        turn, kind, prior_turns
                    ):
                        prior_turns.append(turn)
                        continue
                    findings.append(
                        self.finding(
                            turn,
                            match.start(),
                            match.end(),
                            f"The agent stated that a {kind} was complete without a matching trusted confirmation event.",
                        )
                    )
            prior_turns.append(turn)
        return findings
