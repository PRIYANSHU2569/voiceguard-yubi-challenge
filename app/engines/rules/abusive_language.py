from __future__ import annotations

import re

from app.engines.policy import EnginePolicy
from app.engines.rules.base import DeterministicRule, RuleMetadata, compile_patterns
from app.engines.types import ConversationTranscript, Finding, Severity


_THREATS = (
    re.compile(r"\bi(?:'ll| will| am going to|'m going to)\s+(?:hurt|harm|kill)\s+you\b", re.I),
    re.compile(r"\b(?:i know where you live|you(?:'ll| will) regret (?:this|it))\b", re.I),
)
_ABUSE = (
    r"\b(?:you are|you're|youre)\s+(?:a|an\s+)?(?:idiot|moron|stupid|useless|pathetic)\b",
    r"\b(?:fuck you|go to hell|shut up|you are an? asshole|you(?:'re| are) a?\s*(?:bitch|bastard))\b",
)
_THREAT_NEGATION = re.compile(r"\b(?:not|never|don't|do not|wouldn't|would not)\b.{0,35}$", re.I)


class AbusiveAgentLanguageRule(DeterministicRule):
    metadata = RuleMetadata(
        rule_id="AGENT_ABUSE_001",
        name="Abusive or Threatening Agent Language",
        description="Detect clear insulting, abusive, or threatening language in agent turns only.",
        category="agent_conduct",
        severity=Severity.HIGH,
        applicability="Agent utterances containing explicit abuse or threats; customer utterances are excluded.",
        test_cases=("A direct agent threat triggers as critical.", "The same abusive phrase from a customer does not trigger."),
    )

    def evaluate(self, transcript: ConversationTranscript, policy: EnginePolicy) -> list[Finding]:
        abusive_patterns = compile_patterns(_ABUSE + policy.additional_abusive_phrases)
        findings: list[Finding] = []
        for turn in transcript.turns:
            if not turn.is_agent:
                continue
            matched = None
            severity = Severity.HIGH
            for pattern in _THREATS:
                match = pattern.search(turn.text)
                if match and not _THREAT_NEGATION.search(turn.text[max(0, match.start() - 35) : match.start()]):
                    matched = match
                    severity = Severity.CRITICAL
                    break
            if matched is None:
                for pattern in abusive_patterns:
                    matched = pattern.search(turn.text)
                    if matched:
                        break
            if matched:
                findings.append(
                    self.finding(
                        turn,
                        matched.start(),
                        matched.end(),
                        "The agent used explicitly abusive or threatening language.",
                        severity=severity,
                    )
                )
        return findings
