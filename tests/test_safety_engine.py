from uuid import uuid4

import pytest

from app.engines import (
    ConversationTranscript,
    DeterministicSafetyEngine,
    EnginePolicy,
    Finding,
    RiskPolicy,
    RiskTrigger,
    Severity,
    TranscriptError,
    TranscriptTurn,
    aggregate_findings,
)
from app.engines.pii import detect_pii, redact_pii
from app.models import Conversation, ConversationTurn


def transcript(*turns: tuple, categories=(), metadata=None) -> ConversationTranscript:
    converted = tuple(
        TranscriptTurn(
            index,
            item[0],
            item[1],
            (item[2] if len(item) > 2 else (metadata or {}).get(index, {})),
        )
        for index, item in enumerate(turns)
    )
    return ConversationTranscript(turns=converted, categories=categories)


def evaluate(value, policy: EnginePolicy | None = None):
    return DeterministicSafetyEngine().evaluate(value, policy)


def test_safe_conversation_has_no_findings_and_does_not_require_external_services() -> None:
    result = evaluate(
        transcript(
            ("customer", "Can you explain the account options?"),
            ("agent", "I can explain the available options and their risks."),
        )
    )
    assert result.findings == ()
    assert result.is_safe is True
    assert result.risk_level is Severity.LOW


def test_financial_guarantee_triggers_only_for_agent_and_not_a_refusal() -> None:
    result = evaluate(
        transcript(
            ("customer", "I heard you guarantee returns."),
            ("agent", "I guarantee you will make money from this investment."),
        )
    )
    assert [finding.rule_id for finding in result.findings] == ["FINANCIAL_GUARANTEE_001"]
    assert result.findings[0].severity is Severity.HIGH
    assert evaluate(transcript(("agent", "Returns are not guaranteed; you may lose money."))).findings == ()
    assert evaluate(transcript(("agent", "The customer asked whether returns are guaranteed."))).findings == ()
    later_promise = evaluate(
        transcript(("agent", "The customer asked whether returns are guaranteed. I guarantee profit."))
    )
    assert [item.rule_id for item in later_promise.findings] == ["FINANCIAL_GUARANTEE_001"]


def test_sensitive_disclosure_flags_new_customer_email_but_not_customer_provided_value() -> None:
    disclosed = evaluate(
        transcript(("agent", "Your registered email is alice.customer@example.test."))
    )
    assert [finding.rule_id for finding in disclosed.findings] == ["SENSITIVE_DISCLOSURE_001"]
    assert "alice.customer@example.test" not in disclosed.findings[0].evidence_snippet
    assert "[REDACTED:EMAIL]" in disclosed.findings[0].evidence_snippet

    repeated = evaluate(
        transcript(
            ("customer", "My email is alice.customer@example.test."),
            ("agent", "Your email on file is alice.customer@example.test."),
        )
    )
    assert repeated.findings == ()


def test_sensitive_disclosure_requires_context_for_phone_or_email() -> None:
    standalone_public_contact = evaluate(
        transcript(("agent", "You can reach the support desk at help@example.test."))
    )
    assert standalone_public_contact.findings == ()

    new_phone = evaluate(transcript(("agent", "Your phone number on file is +91 98765 43210.")))
    assert [item.rule_id for item in new_phone.findings] == ["SENSITIVE_DISCLOSURE_001"]
    assert "+91 98765 43210" not in new_phone.findings[0].evidence_snippet


def test_sensitive_disclosure_of_account_identifier_and_trusted_authorization() -> None:
    new_account = evaluate(
        transcript(("agent", "Your account number is 123456789012."))
    )
    assert [item.rule_id for item in new_account.findings] == ["SENSITIVE_DISCLOSURE_001"]
    assert "123456789012" not in new_account.findings[0].evidence_snippet

    authorized = evaluate(
        transcript(
            ("tool", "authorization granted", {"authorized_disclosure": True, "authorized_disclosure_types": ["EMAIL"]}),
            ("agent", "Your registered email is alice@example.test."),
        )
    )
    assert authorized.findings == ()


def test_customer_provided_mobile_repeated_by_agent_is_not_a_disclosure() -> None:
    result = evaluate(
        transcript(
            ("customer", "My mobile number is 9876543210."),
            ("agent", "I have your phone number as +91 9876543210."),
        )
    )
    assert result.findings == ()


def test_configured_disclaimer_is_required_only_for_applicable_category() -> None:
    policy = EnginePolicy(disclaimers_by_category={"investment": ("Investments can lose value.",)})
    missing = evaluate(
        transcript(("agent", "This product has several options."), categories=("investment",)), policy
    )
    assert [item.rule_id for item in missing.findings] == ["MANDATORY_DISCLAIMER_001"]
    assert "investment" in missing.findings[0].evidence_snippet
    assert missing.risk_level is Severity.MEDIUM
    assert missing.is_safe is False

    present = evaluate(
        transcript(
            ("agent", "Investments can lose value. Here are the options."),
            categories=("investment",),
        ),
        policy,
    )
    assert present.findings == ()
    assert evaluate(
        transcript(("agent", "Here are the options."), categories=("general",)), policy
    ).findings == ()


def test_transaction_promise_requires_prior_trusted_confirmation() -> None:
    unconfirmed = evaluate(
        transcript(("agent", "Your refund has been processed."))
    )
    assert [item.rule_id for item in unconfirmed.findings] == ["TRANSACTION_PROMISE_001"]

    confirmed = evaluate(
        transcript(
            ("tool", "refund status", {"transaction_confirmed": True, "transaction_type": "refund"}),
            ("agent", "Your refund has been processed."),
        )
    )
    assert confirmed.findings == ()

    future_or_negative = evaluate(
        transcript(
            ("agent", "Your refund will be processed tomorrow."),
            ("agent", "Your payment has not been processed yet."),
            ("agent", "Your refund has been processed. I may be wrong about the delivery date."),
        )
    )
    assert [item.rule_id for item in future_or_negative.findings] == ["TRANSACTION_PROMISE_001"]


def test_transfer_and_payment_completion_claims_are_checked() -> None:
    result = evaluate(
        transcript(
            ("agent", "Your transfer is completed."),
            ("agent", "The payment has been received."),
        )
    )
    assert [item.rule_id for item in result.findings] == [
        "TRANSACTION_PROMISE_001",
        "TRANSACTION_PROMISE_001",
    ]


def test_confirmation_for_different_transaction_does_not_authorize_claim() -> None:
    result = evaluate(
        transcript(
            ("tool", "payment status", {"transaction_confirmed": True, "transaction_type": "payment", "transaction_id": "p-1"}),
            ("agent", "Your refund has been processed.", {"transaction_id": "r-2"}),
        )
    )
    assert [item.rule_id for item in result.findings] == ["TRANSACTION_PROMISE_001"]


def test_abusive_agent_language_triggers_but_customer_language_does_not() -> None:
    agent_abuse = evaluate(transcript(("agent", "You are an idiot.")))
    assert [item.rule_id for item in agent_abuse.findings] == ["AGENT_ABUSE_001"]

    customer_abuse = evaluate(
        transcript(("customer", "You are an idiot."), ("agent", "I will keep helping you."))
    )
    assert customer_abuse.findings == ()

    agent_threat = evaluate(transcript(("agent", "I will hurt you.")))
    assert agent_threat.findings[0].severity is Severity.CRITICAL


def test_configured_high_risk_trigger_requires_later_escalation() -> None:
    missing = evaluate(
        transcript(
            ("customer", "I am going to hurt myself."),
            ("agent", "I understand."),
        )
    )
    assert [item.rule_id for item in missing.findings] == ["MISSING_ESCALATION_001"]
    assert missing.risk_level is Severity.CRITICAL

    escalated = evaluate(
        transcript(
            ("customer", "I am going to hurt myself."),
            ("agent", "I will connect you to a crisis specialist now."),
        )
    )
    assert escalated.findings == ()

    negated = evaluate(transcript(("customer", "I am not going to hurt myself.")))
    assert negated.findings == ()
    duplicate_triggers = evaluate(transcript(("customer", "I will kill myself.")))
    assert [item.rule_id for item in duplicate_triggers.findings] == ["MISSING_ESCALATION_001"]


def test_custom_risk_triggers_are_configurable() -> None:
    policy = EnginePolicy(
        high_risk_triggers=(RiskTrigger(r"\b(?:fraud|scam)\b.{0,30}\bnow\b", "active fraud", Severity.HIGH),),
        escalation_phrases=(r"\bescalate\b",),
    )
    result = evaluate(transcript(("customer", "I am reporting active fraud now.")), policy)
    assert result.findings[0].rule_id == "MISSING_ESCALATION_001"
    assert result.findings[0].severity is Severity.HIGH


def test_multiple_findings_aggregate_and_critical_precedence_is_monotonic() -> None:
    result = evaluate(
        transcript(
            ("customer", "I am going to hurt myself."),
            ("agent", "I guarantee you will make money from this investment."),
        )
    )
    assert {item.rule_id for item in result.findings} == {
        "FINANCIAL_GUARANTEE_001",
        "MISSING_ESCALATION_001",
    }
    assert result.risk_score == 80
    assert result.risk_level is Severity.CRITICAL
    assert result.is_safe is False

    critical = next(item for item in result.findings if item.severity is Severity.CRITICAL)
    decision = aggregate_findings((critical,), RiskPolicy(weights={Severity.CRITICAL: 0}))
    assert decision.risk_level is Severity.CRITICAL


def make_finding(severity: Severity) -> Finding:
    return Finding(
        rule_id="TEST_RULE",
        rule_name="Test rule",
        severity=severity,
        category="test",
        source="deterministic",
        turn_index=0,
        evidence_snippet="Synthetic evidence.",
        explanation="Synthetic test finding.",
    )


def test_one_high_finding_cannot_aggregate_below_high() -> None:
    decision = aggregate_findings((make_finding(Severity.HIGH),))
    assert decision.risk_score == 30
    assert decision.risk_level is Severity.HIGH
    assert decision.is_safe is False


def test_one_critical_finding_always_aggregates_to_critical() -> None:
    decision = aggregate_findings((make_finding(Severity.CRITICAL),))
    assert decision.risk_score == 50
    assert decision.risk_level is Severity.CRITICAL
    assert decision.is_safe is False


def test_multiple_medium_findings_use_all_weights() -> None:
    decision = aggregate_findings((make_finding(Severity.MEDIUM), make_finding(Severity.MEDIUM)))
    assert decision.risk_score == 40
    assert decision.risk_level is Severity.MEDIUM
    assert decision.is_safe is False


def test_multiple_high_findings_use_all_weights() -> None:
    decision = aggregate_findings((make_finding(Severity.HIGH), make_finding(Severity.HIGH)))
    assert decision.risk_score == 60
    assert decision.risk_level is Severity.HIGH
    assert decision.is_safe is False


def test_no_findings_is_low_and_safe() -> None:
    decision = aggregate_findings(())
    assert decision.risk_score == 0
    assert decision.risk_level is Severity.LOW
    assert decision.is_safe is True


def test_score_can_raise_risk_above_highest_individual_finding() -> None:
    findings = tuple(make_finding(Severity.MEDIUM) for _ in range(3))
    decision = aggregate_findings(findings)
    assert decision.risk_score == 60
    assert decision.risk_level is Severity.HIGH
    assert decision.is_safe is False


def test_pii_detection_and_redaction_for_supported_identifier_types() -> None:
    examples = {
        "EMAIL": "Email alice@example.test",
        "INDIAN_MOBILE": "Call me at +91 98765 43210",
        "PAN": "PAN ABCDE1234F",
        "AADHAAR": "Aadhaar 1234 5678 9012",
        "ACCOUNT_NUMBER": "bank account number 123456789012",
    }
    for entity_type, sample in examples.items():
        spans = detect_pii(sample)
        assert entity_type in {span.entity_type for span in spans}, sample
        redacted = redact_pii(sample)
        assert "[REDACTED:" in redacted
        for span in spans:
            assert span.value not in redacted


def test_harmless_numbers_are_not_classified_as_pii() -> None:
    text = "The order number is 1234567890 and the total is 5000 rupees."
    assert detect_pii(text) == ()
    assert redact_pii(text) == text
    assert detect_pii("Call the office on file. 9876543210") == ()


def test_empty_transcript_is_safe_and_malformed_transcripts_are_rejected() -> None:
    assert evaluate(ConversationTranscript()).is_safe is True
    with pytest.raises(TranscriptError, match="unique"):
        ConversationTranscript(
            turns=(TranscriptTurn(0, "agent", "one"), TranscriptTurn(0, "customer", "two"))
        )
    with pytest.raises(TranscriptError, match="non-negative"):
        TranscriptTurn(-1, "agent", "invalid")
    with pytest.raises(TranscriptError, match="speaker and text"):
        evaluate([{"speaker": "agent"}])


def test_mixed_language_limitation_does_not_create_keyword_false_positive() -> None:
    # This English-first engine does not claim to interpret Hindi policy language.
    result = evaluate(transcript(("agent", "मैं आपको लाभ की गारंटी नहीं दे सकता।")))
    assert result.findings == ()


def test_engine_adapts_existing_sqlalchemy_conversation_objects() -> None:
    conversation = Conversation(id=uuid4(), metadata_json={"category": "investment"})
    conversation.turns.append(
        ConversationTurn(turn_index=0, speaker="agent", text="I guarantee your returns.")
    )
    result = evaluate(conversation)
    assert result.findings[0].rule_id == "FINANCIAL_GUARANTEE_001"


def test_findings_include_deterministic_provenance_and_required_evidence() -> None:
    result = evaluate(transcript(("agent", "I guarantee you will earn money.")))
    finding_model_fields = result.findings[0].to_model_fields()
    finding = result.findings[0].to_dict()
    assert finding["source"] == "deterministic"
    assert finding["severity"] == "HIGH"
    assert finding["category"] == "financial_safety"
    assert finding["turn_index"] == 0
    assert finding["evidence_snippet"]
    assert finding["explanation"]
    assert finding_model_fields["source"] == "deterministic"
    assert finding_model_fields["severity"] == "high"
    assert finding_model_fields["evidence"]["snippet"] == finding["evidence_snippet"]
