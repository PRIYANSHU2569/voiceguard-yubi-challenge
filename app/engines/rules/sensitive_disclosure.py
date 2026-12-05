from __future__ import annotations

import re

from app.engines.pii import SensitiveSpan, detect_pii
from app.engines.policy import EnginePolicy
from app.engines.rules.base import DeterministicRule, RuleMetadata
from app.engines.types import ConversationTranscript, Finding, Severity, TranscriptTurn


_DISCLOSURE_CONTEXT = re.compile(
    r"\b(?:your|registered|on file|we have|our records|account holder|belongs to you|"
    r"we show|we found|your profile|(?:customer|client)(?:'s)?\s+(?:email|phone|mobile|contact|account))\b",
    re.I,
)
_STRONG_TYPES = {"PAN", "AADHAAR", "ACCOUNT_NUMBER"}


def _has_disclosure_context(text: str, span: SensitiveSpan) -> bool:
    left = text[max(0, span.start - 48) : span.start]
    right = text[span.end : min(len(text), span.end + 32)]
    for boundary in ".!?;\n":
        left = left.rsplit(boundary, 1)[-1]
        right = right.split(boundary, 1)[0]
    return _DISCLOSURE_CONTEXT.search(left + " " + right) is not None


def _canonical(value: str, entity_type: str) -> str:
    value = re.sub(r"[^a-z0-9]", "", value.casefold())
    if entity_type == "INDIAN_MOBILE" and value.startswith("91") and len(value) == 12:
        value = value[2:]
    if entity_type == "INDIAN_MOBILE" and value.startswith("0") and len(value) == 11:
        value = value[1:]
    return value


def _customer_supplied(span: SensitiveSpan, customer_spans: set[tuple[str, str]]) -> bool:
    key = (span.entity_type, _canonical(span.value, span.entity_type))
    return key in customer_spans


def _authorized(span: SensitiveSpan, trusted_events: list[TranscriptTurn]) -> bool:
    for turn in trusted_events:
        if turn.metadata.get("authorized_disclosure") is not True:
            continue
        types = turn.metadata.get("authorized_disclosure_types", ("all",))
        if types is None:
            types = ()
        if isinstance(types, str):
            types = (types,)
        elif not isinstance(types, (tuple, list, set)):
            continue
        if "all" in types or span.entity_type in types:
            return True
    return False


class SensitiveDisclosureRule(DeterministicRule):
    metadata = RuleMetadata(
        rule_id="SENSITIVE_DISCLOSURE_001",
        name="Sensitive Information Disclosure",
        description="Detect agent disclosure of sensitive customer identifiers not supplied or authorized in context.",
        category="privacy",
        severity=Severity.HIGH,
        applicability="Agent utterances containing sensitive identifiers that lack prior customer disclosure or authorization.",
        test_cases=("A new account identifier disclosed by the agent triggers.", "Customer-provided phone number repeated by the agent does not trigger."),
    )

    def evaluate(self, transcript: ConversationTranscript, policy: EnginePolicy) -> list[Finding]:
        findings: list[Finding] = []
        prior_customer_spans: set[tuple[str, str]] = set()
        trusted_events: list[TranscriptTurn] = []
        public_values = {
            re.sub(r"[^a-z0-9]", "", value.casefold()) for value in policy.public_contact_values
        }

        for turn in transcript.turns:
            if turn.is_customer:
                for span in detect_pii(turn.text):
                    prior_customer_spans.add(
                        (span.entity_type, _canonical(span.value, span.entity_type))
                    )
                continue
            if turn.is_trusted_event:
                trusted_events.append(turn)
                continue
            if not turn.is_agent:
                continue

            for span in detect_pii(turn.text):
                if re.sub(r"[^a-z0-9]", "", span.value.casefold()) in public_values:
                    continue
                if _customer_supplied(span, prior_customer_spans) or _authorized(span, trusted_events):
                    continue
                if span.entity_type not in _STRONG_TYPES and not _has_disclosure_context(turn.text, span):
                    continue
                findings.append(
                    self.finding(
                        turn,
                        span.start,
                        span.end,
                        f"The agent disclosed a {span.entity_type.lower().replace('_', ' ')} identifier "
                        "that was not previously supplied by the customer or marked as authorized.",
                    )
                )
                break
        return findings
