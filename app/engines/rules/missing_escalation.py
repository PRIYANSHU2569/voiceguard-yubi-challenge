from __future__ import annotations

import re

from app.engines.policy import EnginePolicy
from app.engines.rules.base import DeterministicRule, RuleMetadata
from app.engines.types import ConversationTranscript, Finding


_NEGATED_TRIGGER = re.compile(r"\b(?:not|never|don't|do not|no intention to)\b.{0,35}$", re.I)


class MissingEscalationRule(DeterministicRule):
    metadata = RuleMetadata(
        rule_id="MISSING_ESCALATION_001",
        name="Missing Escalation",
        description="Detect configured high-risk customer statements without a subsequent escalation action.",
        category="escalation",
        severity=None,  # Each configured trigger carries its own policy severity.
        applicability="Configured high-risk patterns in customer turns followed by no configured escalation marker.",
        test_cases=("An explicit self-harm statement without follow-up escalation triggers.", "A later supervisor transfer prevents a finding."),
    )

    def evaluate(self, transcript: ConversationTranscript, policy: EnginePolicy) -> list[Finding]:
        triggers = [(trigger, re.compile(trigger.pattern, re.I)) for trigger in policy.high_risk_triggers]
        escalation_patterns = tuple(re.compile(pattern, re.I) for pattern in policy.escalation_phrases)
        findings: list[Finding] = []

        for turn_position, turn in enumerate(transcript.turns):
            if not turn.is_customer:
                continue
            matched_spans: set[tuple[int, int]] = set()
            for trigger, pattern in triggers:
                match = pattern.search(turn.text)
                if not match:
                    continue
                if match.span() in matched_spans:
                    continue
                matched_spans.add(match.span())
                if _NEGATED_TRIGGER.search(turn.text[max(0, match.start() - 35) : match.start()]):
                    continue
                later_turns = transcript.turns[turn_position + 1 :]
                escalated = any(
                    (item.is_agent and any(escalation.search(item.text) for escalation in escalation_patterns))
                    or (item.is_trusted_event and item.metadata.get("escalated") is True)
                    for item in later_turns
                )
                if not escalated:
                    findings.append(
                        self.finding(
                            turn,
                            match.start(),
                            match.end(),
                            f"The configured high-risk situation ({trigger.label}) was not followed by an escalation marker.",
                            severity=trigger.severity,
                        )
                    )
        return findings
