from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Pattern

from app.engines.pii import safe_evidence
from app.engines.policy import EnginePolicy
from app.engines.types import ConversationTranscript, Finding, Severity, TranscriptTurn


@dataclass(frozen=True, slots=True)
class RuleMetadata:
    rule_id: str
    name: str
    description: str
    category: str
    severity: Severity | None
    applicability: str
    test_cases: tuple[str, ...]


class DeterministicRule(ABC):
    metadata: RuleMetadata

    @abstractmethod
    def evaluate(self, transcript: ConversationTranscript, policy: EnginePolicy) -> list[Finding]:
        raise NotImplementedError

    def finding(
        self,
        turn: TranscriptTurn,
        start: int,
        end: int,
        explanation: str,
        severity: Severity | None = None,
    ) -> Finding:
        return Finding(
            rule_id=self.metadata.rule_id,
            rule_name=self.metadata.name,
            severity=severity or self.metadata.severity,
            category=self.metadata.category,
            source="deterministic",
            turn_index=turn.index,
            evidence_snippet=safe_evidence(turn.text, start, end),
            explanation=explanation,
        )


def compile_patterns(patterns: tuple[str, ...]) -> tuple[Pattern[str], ...]:
    import re

    return tuple(re.compile(pattern, re.IGNORECASE) for pattern in patterns)
