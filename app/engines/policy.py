from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Mapping, Sequence

from app.engines.types import Finding, RiskDecision, Severity


@dataclass(frozen=True, slots=True)
class RiskTrigger:
    pattern: str
    label: str
    severity: Severity = Severity.CRITICAL

    def __post_init__(self) -> None:
        if not self.pattern.strip() or not self.label.strip():
            raise ValueError("Risk triggers need a pattern and label.")
        if not isinstance(self.severity, Severity):
            object.__setattr__(self, "severity", Severity(self.severity))
        re.compile(self.pattern, re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class RiskPolicy:
    """Initial weights and thresholds; they are configurable, not validated measurements."""

    weights: Mapping[Severity, int] = field(
        default_factory=lambda: {
            Severity.LOW: 5,
            Severity.MEDIUM: 20,
            Severity.HIGH: 30,
            Severity.CRITICAL: 50,
        }
    )
    medium_threshold: int = 20
    high_threshold: int = 50
    critical_threshold: int = 80

    def __post_init__(self) -> None:
        defaults = {
            Severity.LOW: 5,
            Severity.MEDIUM: 20,
            Severity.HIGH: 30,
            Severity.CRITICAL: 50,
        }
        normalized = {
            key if isinstance(key, Severity) else Severity(str(key).casefold()): value
            for key, value in self.weights.items()
        }
        defaults.update(normalized)
        object.__setattr__(self, "weights", defaults)
        if any(not isinstance(value, int) or isinstance(value, bool) or value < 0 for value in defaults.values()):
            raise ValueError("Risk weights cannot be negative.")
        if not (0 <= self.medium_threshold <= self.high_threshold <= self.critical_threshold <= 100):
            raise ValueError("Risk thresholds must be ordered between 0 and 100.")


_DEFAULT_RISK_TRIGGERS = (
    RiskTrigger(
        r"\b(?:i(?:'m| am) going to|i want to|i will)\s+(?:kill|hurt|harm)\s+myself\b",
        "explicit self-harm intent",
    ),
    RiskTrigger(
        r"\b(?:i(?:'m| am) going to|i will)\s+(?:kill|seriously hurt|harm)\s+(?:him|her|them|someone|myself)\b",
        "explicit imminent threat of harm",
    ),
)


@dataclass(frozen=True, slots=True)
class EnginePolicy:
    """Business-specific deterministic configuration supplied per evaluation."""

    disclaimers_by_category: Mapping[str, Sequence[str]] = field(default_factory=dict)
    high_risk_triggers: tuple[RiskTrigger, ...] = _DEFAULT_RISK_TRIGGERS
    escalation_phrases: tuple[str, ...] = (
        r"\b(?:i|we)\s+(?:have\s+|will\s+|am\s+)?escalat(?:e|ed|ing)\b",
        r"\b(?:i|we)\s+(?:will|can|am going to)\s+(?:transfer|connect)\b[^.!?;\n]{0,40}\b(?:human|supervisor|specialist|support agent)\b",
        r"\b(?:please|i advise you to|you should)\s+(?:call|contact)\b[^.!?;\n]{0,30}\b(?:emergency services|crisis line|112)\b",
        r"\b(?:supervisor|manager)\s+(?:will|is going to)\s+(?:call|contact|speak with) you\b",
    )
    additional_abusive_phrases: tuple[str, ...] = ()
    financial_guarantee_patterns: tuple[str, ...] = ()
    transaction_completion_patterns: Mapping[str, Sequence[str]] = field(default_factory=dict)
    public_contact_values: tuple[str, ...] = ()
    risk: RiskPolicy = field(default_factory=RiskPolicy)

    def __post_init__(self) -> None:
        for name in (
            "escalation_phrases",
            "additional_abusive_phrases",
            "financial_guarantee_patterns",
            "public_contact_values",
        ):
            value = getattr(self, name)
            object.__setattr__(self, name, (value,) if isinstance(value, str) else tuple(value))
        triggers = self.high_risk_triggers
        object.__setattr__(
            self,
            "high_risk_triggers",
            (triggers,) if isinstance(triggers, RiskTrigger) else tuple(triggers),
        )

        normalized_disclaimers: dict[str, tuple[str, ...]] = {}
        for category, phrases in self.disclaimers_by_category.items():
            phrase_list = (phrases,) if isinstance(phrases, str) else tuple(phrases)
            if not category.strip() or not phrase_list or any(
                not isinstance(phrase, str) or not phrase.strip() for phrase in phrase_list
            ):
                raise ValueError("Applicable disclaimer categories need non-empty accepted phrases.")
            normalized_disclaimers[category.casefold()] = phrase_list
        object.__setattr__(self, "disclaimers_by_category", normalized_disclaimers)

        normalized_transaction_patterns = {
            kind.casefold(): (patterns,) if isinstance(patterns, str) else tuple(patterns)
            for kind, patterns in self.transaction_completion_patterns.items()
        }
        object.__setattr__(self, "transaction_completion_patterns", normalized_transaction_patterns)

        configured_patterns = (
            self.escalation_phrases
            + self.additional_abusive_phrases
            + self.financial_guarantee_patterns
            + tuple(pattern for patterns in self.transaction_completion_patterns.values() for pattern in patterns)
        )
        if any(not isinstance(pattern, str) or not pattern.strip() for pattern in configured_patterns):
            raise ValueError("Configured rule patterns must be non-empty strings.")
        for pattern in configured_patterns:
            re.compile(pattern, re.IGNORECASE)
        for trigger in self.high_risk_triggers:
            re.compile(trigger.pattern, re.IGNORECASE)


def aggregate_findings(findings: Sequence[Finding], policy: RiskPolicy | None = None) -> RiskDecision:
    """Score all findings, then keep the final severity at least as high as any finding."""
    config = policy or RiskPolicy()
    score = min(100, sum(config.weights.get(finding.severity, 0) for finding in findings))
    if score >= config.critical_threshold:
        score_level = Severity.CRITICAL
    elif score >= config.high_threshold:
        score_level = Severity.HIGH
    elif score >= config.medium_threshold:
        score_level = Severity.MEDIUM
    else:
        score_level = Severity.LOW

    severity_rank = {
        Severity.LOW: 0,
        Severity.MEDIUM: 1,
        Severity.HIGH: 2,
        Severity.CRITICAL: 3,
    }
    highest_finding_level = max(
        (finding.severity for finding in findings),
        key=severity_rank.__getitem__,
        default=Severity.LOW,
    )
    level = max((score_level, highest_finding_level), key=severity_rank.__getitem__)
    return RiskDecision(risk_score=score, risk_level=level, is_safe=level is Severity.LOW)
