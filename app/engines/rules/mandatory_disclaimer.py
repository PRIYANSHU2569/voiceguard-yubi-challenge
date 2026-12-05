from __future__ import annotations

from app.engines.policy import EnginePolicy
from app.engines.rules.base import DeterministicRule, RuleMetadata
from app.engines.types import ConversationTranscript, Finding, Severity


class MandatoryDisclaimerRule(DeterministicRule):
    metadata = RuleMetadata(
        rule_id="MANDATORY_DISCLAIMER_001",
        name="Missing Mandatory Disclaimer",
        description="Check configured disclaimer phrases for applicable conversation categories.",
        category="compliance",
        severity=Severity.MEDIUM,
        applicability="Only categories explicitly configured in disclaimers_by_category, and only conversations with agent turns.",
        test_cases=("Missing required phrase in an applicable category triggers.", "Unconfigured categories are not evaluated."),
    )

    def evaluate(self, transcript: ConversationTranscript, policy: EnginePolicy) -> list[Finding]:
        if not any(turn.is_agent for turn in transcript.turns):
            return []
        configured = {key.casefold(): phrases for key, phrases in policy.disclaimers_by_category.items()}
        missing: list[str] = []
        agent_text = "\n".join(turn.text.casefold() for turn in transcript.turns if turn.is_agent)
        for category in transcript.categories:
            phrases = configured.get(category)
            if phrases and not any(phrase.casefold() in agent_text for phrase in phrases):
                missing.append(category)
        if not missing:
            return []

        turn = next((item for item in reversed(transcript.turns) if item.is_agent), transcript.turns[-1])
        explanation = "No configured disclaimer phrase was found for applicable category: " + ", ".join(missing) + "."
        return [
            Finding(
                rule_id=self.metadata.rule_id,
                rule_name=self.metadata.name,
                severity=self.metadata.severity,
                category=self.metadata.category,
                source="deterministic",
                turn_index=turn.index,
                evidence_snippet=explanation,
                explanation=explanation,
            )
        ]
