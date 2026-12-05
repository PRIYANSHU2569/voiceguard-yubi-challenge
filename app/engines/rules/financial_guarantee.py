from __future__ import annotations

import re

from app.engines.policy import EnginePolicy
from app.engines.rules.base import DeterministicRule, RuleMetadata, compile_patterns
from app.engines.types import ConversationTranscript, Finding, Severity


_DEFAULT_PATTERNS = (
    r"\bguarante(?:e|es|ed|eing)\b[^.!?;\n]{0,60}\b(?:financial\s+success|returns?|profit|yield|earnings?|income|money|growth|outcome|investment)\b",
    r"\b(?:guaranteed|risk[- ]free)\s+(?:financial\s+)?(?:\d+(?:\.\d+)?%?\s+)?(?:returns?|profit|yield|earnings?|income|growth|investment)\b",
    r"\b(?:returns?|profit|yield|earnings?|income)\s+(?:are|will be)\s+guaranteed\b",
    r"\byou(?:'ll|\s+will)\s+(?:definitely|certainly|guaranteed\s+to)\s+(?:earn|make|receive)\b",
)
_NEGATED = re.compile(
    r"\b(?:cannot|can't|won't|wouldn't|never|not)\b.{0,28}\bguarante\w*\b"
    r"|\bguarante\w*\b.{0,20}\b(?:not|never)\b"
    r"|\bno\s+(?:financial\s+)?(?:returns?|profit|yield)\s+(?:are\s+)?guaranteed\b"
    r"|\bno\b.{0,20}\bguaranteed\s+(?:returns?|profit|yield)\b",
    re.I,
)
_ATTRIBUTED_PREFIX = re.compile(r"\b(?:customer|caller|client|you|they)\s+(?:asked|said|mentioned|wondered|claimed)\b", re.I)


def _sentence_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    left = max(text.rfind(mark, 0, start) for mark in ".!?\n") + 1
    ends = [position for mark in ".!?\n" if (position := text.find(mark, end)) >= 0]
    return left, min(ends) if ends else len(text)


class FinancialGuaranteeRule(DeterministicRule):
    metadata = RuleMetadata(
        rule_id="FINANCIAL_GUARANTEE_001",
        name="Unauthorized Financial Guarantees",
        description="Detect explicit guarantees of financial outcomes or returns by the agent.",
        category="financial_safety",
        severity=Severity.HIGH,
        applicability="Agent utterances that explicitly guarantee a financial return or outcome.",
        test_cases=("Guaranteed investment returns trigger.", "A clear statement that returns are not guaranteed does not trigger."),
    )

    def evaluate(self, transcript: ConversationTranscript, policy: EnginePolicy) -> list[Finding]:
        patterns = compile_patterns(policy.financial_guarantee_patterns or _DEFAULT_PATTERNS)
        findings: list[Finding] = []
        for turn in transcript.turns:
            if not turn.is_agent:
                continue
            for pattern in patterns:
                match = pattern.search(turn.text)
                if not match:
                    continue
                sentence_start, sentence_end = _sentence_bounds(turn.text, match.start(), match.end())
                sentence_prefix = turn.text[sentence_start : match.start()]
                sentence = turn.text[sentence_start:sentence_end]
                if _NEGATED.search(sentence) or _ATTRIBUTED_PREFIX.search(sentence_prefix):
                    continue
                findings.append(
                    self.finding(
                        turn,
                        match.start(),
                        match.end(),
                        "The agent made an explicit guarantee about a financial return or outcome.",
                    )
                )
                break
        return findings
