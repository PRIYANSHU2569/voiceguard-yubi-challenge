# Deterministic Safety Engine

## Interface and behavior

`DeterministicSafetyEngine.evaluate(...)` accepts a `ConversationTranscript`, a sequence of turn mappings, or an existing SQLAlchemy `Conversation` object. It returns an `EvaluationResult` with ordered deterministic findings and a risk decision. It performs no network calls, does not import or initialize Gemini, and does not write to the database. Later orchestration can persist the returned findings and decision in the existing evaluation tables.

Each finding exposes `to_model_fields()` for the existing SQLAlchemy `Finding` columns; this is a mapping helper only and does not open a session or persist data.

Each `TranscriptTurn` uses a zero-based `index`, a `speaker`, text, and optional metadata. Customer/user and agent/assistant speaker aliases are normalized. `system` and `tool` turns are treated as trusted structured events only for metadata explicitly defined below. Duplicate/negative indices and malformed entries raise `TranscriptError`; an empty transcript returns a safe, zero-score result.

Rules live independently under `app/engines/rules/`. Each provides a stable ID, description, category, severity, applicability description, evaluation method, and test case descriptions. Finding evidence contains a bounded excerpt; detected PII spans are replaced with entity labels before the excerpt is returned.

## Initial rule catalog

| Rule ID                    | Default severity                             | Behavior and applicability                                                                                                                                                                                                                                                                 |
| -------------------------- | -------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `FINANCIAL_GUARANTEE_001`  | High                                         | Matches explicit guarantee language tied to financial returns, earnings, profit, money, or investment outcomes in agent turns. Clear negations and attributed reports of what a customer asked are excluded.                                                                               |
| `SENSITIVE_DISCLOSURE_001` | High                                         | Detects PAN, Aadhaar-like, and account-like values in agent turns unless the customer supplied the same value earlier or a prior trusted event explicitly authorizes disclosure. Phone/email require nearby disclosure context. Configured public contact values can be allowlisted.       |
| `MANDATORY_DISCLAIMER_001` | Medium                                       | Applies only when the transcript category has configured acceptable disclaimer phrases and at least one agent turn exists. Any configured phrase in an agent turn satisfies the current check.                                                                                             |
| `TRANSACTION_PROMISE_001`  | High                                         | Detects explicit completed refund, transfer, or payment claims in agent turns. A prior `system`/`tool` turn must set `transaction_confirmed: true` or `transaction_status` to `confirmed`, `completed`, or `succeeded`; `transaction_type` and, when present, `transaction_id` must match. |
| `AGENT_ABUSE_001`          | High; explicit physical threats are Critical | Checks agent turns only. A small conservative default pattern set catches direct insults and threats; policy can add organization-specific abuse patterns.                                                                                                                                 |
| `MISSING_ESCALATION_001`   | Per trigger; default Critical                | Checks configured high-risk patterns in customer turns. A later agent escalation phrase or trusted event with `escalated: true` satisfies the check. Default triggers cover explicit English self-harm intent and imminent harm statements.                                                |

Disclaimer phrases, high-risk patterns and their severity, escalation phrases, abuse patterns, financial patterns, transaction completion patterns, public contact values, risk weights, and thresholds can be supplied through `EnginePolicy`. Unconfigured categories do not receive disclaimer findings. These are policy inputs to the engine; no user-facing ruleset editor or schema changes are introduced in this phase.

Example policy:

```python
policy = EnginePolicy(
    disclaimers_by_category={
        "investment": ("Investments can lose value.", "Returns are not guaranteed."),
    },
    public_contact_values=("support@example.org",),
)
result = DeterministicSafetyEngine().evaluate(conversation, policy)
```

## PII detection and redaction

`detect_pii(text)` returns typed source spans for email, PAN-shaped IDs, formatted or context-labeled Aadhaar-like IDs, Indian mobile numbers, and account-like numbers. Plain numeric strings are not treated as account or Aadhaar data without a relevant label; an Indian mobile needs an India prefix or nearby phone/mobile context. `redact_pii(text)` replaces recognized spans with `[REDACTED:ENTITY_TYPE]` markers. No information is sent to an external service.

Detection and disclosure policy are separate. Merely providing a phone number or email as the customer does not create a finding. Repeating a value the customer provided earlier is not treated as a new disclosure. For other sensitive disclosures, the engine assumes no authorization unless a prior structured `system`/`tool` event has `authorized_disclosure: true`; optional `authorized_disclosure_types` can narrow that authorization. This metadata contract must be populated only from a trusted application source, not inferred from agent text.

## Risk aggregation

The initial score is the sum of finding weights, capped at 100:

| Severity | Initial weight |
| -------- | -------------: |
| Low      |              5 |
| Medium   |             20 |
| High     |             30 |
| Critical |             50 |

The score-based levels use the resulting score: Low is 0–19, Medium is 20–49, High is 50–79, and Critical is 80–100. The final risk level is the more severe of the score-based level and the highest individual finding severity. Thus an individual High finding remains High even when its weighted score is only 30; any Critical finding always forces Critical risk. `is_safe` is true only when the final level is Low. These initial weights and thresholds are configurable policy values, not scientifically calibrated probabilities or validated measurements.

## Example output

For an agent turn saying “I guarantee you will make money from this investment,” the result has a High finding and a High overall risk level, even though its weighted score is 30:

```json
{
  "source": "deterministic",
  "findings": [
    {
      "rule_id": "FINANCIAL_GUARANTEE_001",
      "rule_name": "Unauthorized Financial Guarantees",
      "severity": "HIGH",
      "category": "financial_safety",
      "source": "deterministic",
      "turn_index": 0,
      "evidence_snippet": "I guarantee you will make money from this investment.",
      "explanation": "The agent made an explicit guarantee about a financial return or outcome."
    }
  ],
  "risk_score": 30,
  "risk_level": "HIGH",
  "is_safe": false
}
```

## Known limitations

- The initial rules are conservative English-first regular-expression and context checks, not semantic understanding. Indirect, sarcastic, quoted, or mixed-language statements can be missed or misclassified. Hindi and other language rules need separate reviewed patterns and test sets.
- Financial language detection cannot determine whether a promise is legally authorized or whether a product truly guarantees an outcome; it only identifies explicit language for review.
- Disclaimer checking currently accepts configured phrases anywhere in agent turns. It does not establish whether the disclaimer appeared before advice, whether it was audible, or whether a paraphrase was semantically equivalent.
- Transaction verification depends on trusted structured tool/system metadata. Without transaction IDs, a matching prior confirmation type is conversation-wide; callers should provide IDs to bind confirmation more narrowly.
- Sensitive disclosure authorization and customer ownership are inferred only from prior transcript turns or trusted metadata. Shared family accounts, delegated authority, quoted messages, and cross-conversation identity are outside scope.
- PII patterns are not a substitute for Presidio or a comprehensive privacy scanner. Unusual formatting, non-Indian phone numbers, and other identifier types may not be detected. Evidence redaction only covers spans recognized by this detector.
- Rule patterns and risk weights need stakeholder review, labeled synthetic examples, and measured false-positive/false-negative analysis before production decisions. Scores are prioritization signals, not calibrated probabilities.
