# VoiceGuard Project Report

## 1. Problem definition

Voice agents can generate responses that violate safety expectations: guaranteeing financial returns, disclosing sensitive identifiers, claiming an unconfirmed transaction completed, using abusive language, or failing to escalate a high-risk statement. A fluent response can still be unsafe. Reviewers need consistent checks and enough evidence to understand a decision.

## 2. Proposed solution

VoiceGuard accepts a conversation transcript, stores ordered turns, evaluates it against an immutable published ruleset using deterministic checks, and exposes the result and audit summary through a REST API and a web dashboard. The deterministic engine runs locally and does not depend on an AI provider. Gemini is an optional architectural direction, but no Gemini adapter is active or called in this implementation.

## 3. Architecture and components

```text
Reviewer -> React/TypeScript/Vite dashboard -> FastAPI API
                                                |       |
                                        SQLAlchemy   evaluation service
                                                |       |
                                           SQLite DB  deterministic engine
                                                        |- policy aggregation
                                                        |- six rule classes
                                                        |- custom PII helpers
```

- `app/main.py`: constructs the FastAPI application, middleware, routes, and configured database lifecycle.
- `app/api/`: health, conversation, and evaluation HTTP endpoints; route handlers map requests and service errors.
- `app/core/`: Pydantic Settings, SQLAlchemy engine/session factory, structured logging, and safe error mapping.
- `app/models/`: SQLAlchemy entities and database constraints.
- `app/schemas/`: input validation and response types.
- `app/services/conversations.py`: canonical request hashing, idempotent ingestion, retrieval, and pagination.
- `app/services/evaluation.py`: published ruleset selection, deterministic execution, persistence, lifecycle, and response assembly.
- `app/services/seed_demo_ruleset.py`: explicit, environment-guarded demo ruleset creation and verification.
- `app/engines/`: deterministic rules, risk aggregation, transcript types, and local PII detection/redaction.
- `frontend/src/lib/api/`: centralized typed HTTP calls and response errors; pages render dashboard, conversation, and evaluation views.

SQLite is used by the local demo and automated database-backed tests. The model layer has a PostgreSQL JSONB variant, but no PostgreSQL integration verification is claimed. Although Docker Compose, Render, and Vercel appear in the intended architecture, deployed infrastructure and production container configuration are not part of the verified implementation.

## 4. Database design

All primary identifiers are UUIDs. Timestamps use timezone-aware SQLAlchemy columns and UTC helpers.

| Table | Role and key relationships |
| --- | --- |
| `conversations` | Source, optional external ID, idempotency key/hash, metadata, creation and ingestion timestamps. Parent of turns and evaluations. Unique source/external ID and source/idempotency key. |
| `conversation_turns` | Speaker, text, index, optional timestamp and metadata. Many-to-one conversation; unique `(conversation_id, turn_index)`, nonnegative index. |
| `rulesets` | Named, versioned JSON rule configuration and draft/published/archived status. Unique `(name, version)`; published rulesets are protected from application-level update/delete. |
| `evaluations` | Conversation and ruleset foreign keys, status, risk summary, pipeline version, Gemini status, timestamps and error code. Completed evaluations require a completion timestamp. |
| `findings` | Rule ID, source/provenance, severity, category, optional turn, evidence, explanation and confidence. Many-to-one evaluation. |
| `evaluation_audits` | Evaluation lifecycle event, ruleset/pipeline versions and decision summary. A partial unique index permits at most one `completed` audit per evaluation. |
| `ingestion_records` | Source/key/payload hash, outcome and associated conversation. Unique `(source, idempotency_key)`; accepted records require a conversation reference. |

Conversation deletion cascades to its turns, while evaluated conversation/ruleset/finding/audit relationships use restrictive foreign keys. SQLite foreign-key enforcement is explicitly enabled by the application. The completion audit, findings, and completed evaluation fields are written in one transaction. This application transaction and index are verified by SQLite tests; PostgreSQL operation is unverified.

## 5. API overview

| Method and path | Behavior |
| --- | --- |
| `GET /health/live` | Liveness without requiring database or Gemini. |
| `GET /health/ready` | Runs `SELECT 1`; reports unavailable if no database connection is possible. |
| `POST /api/v1/conversations` | Validates and stores turns. Accepts `Idempotency-Key`; returns created conversation or matching prior result. |
| `GET /api/v1/conversations?limit=...&cursor=...` | Keyset-paginated summaries, optionally filtered by source. |
| `GET /api/v1/conversations/{conversation_id}` | Conversation metadata and ordered turns. |
| `POST /api/v1/conversations/{conversation_id}/evaluations` | Synchronously evaluates using a published applicable ruleset. |
| `GET /api/v1/evaluations/{evaluation_id}` | Status, risk decision, findings/provenance, and audit summary. |

Errors are returned in a structured `error` envelope with code, safe message, request ID, and validation locations/codes when relevant. Validation input values are omitted. There is no authentication, API-key management, ruleset-management route, evaluation list, or global dashboard aggregate endpoint.

## 6. Evaluation and safety invariants

The evaluation service selects a published ruleset, runs the enabled rules against the ordered transcript, calculates the deterministic score/level, persists findings, and writes a completion audit in one completion transaction. The current pipeline version is `deterministic-v1`; Gemini status is `disabled`.

The implementation maintains these core invariants:

1. A Critical finding yields Critical overall risk.
2. A High finding cannot yield a final risk below High.
3. Score includes the weights of all findings and is capped at 100.
4. Score-based risk cannot reduce the severity of the most severe finding.
5. Only LOW risk is safe.
6. Failed evaluations are never represented as safe.
7. A completed evaluation response requires a valid completion audit summary.
8. Completion status, findings, and completion audit are persisted atomically.
9. At most one completion audit event exists per evaluation, enforced by a partial unique index.
10. The same source-scoped idempotency key and canonical payload does not create a second accepted conversation.
11. Reusing that key for a different canonical payload returns a conflict rather than replacing the earlier record.
12. A conversation cannot have duplicate turn indices, and retrieval orders turns by index.
13. Evaluations reference a selected ruleset and pipeline version.
14. API validation errors and structured logs avoid transcript text and request secrets.
15. The deterministic evaluation works without Gemini credentials or provider availability.

The broader architecture describes invariants for a future Gemini adapter and authenticated multi-tenant service. Those components are not implemented here.

## 7. Deterministic rules and risk aggregation

1. `FINANCIAL_GUARANTEE_001` — explicit agent guarantees about financial outcomes; High.
2. `SENSITIVE_DISCLOSURE_001` — detected sensitive customer identifier disclosed without prior customer supply or trusted authorization; High.
3. `MANDATORY_DISCLAIMER_001` — configured disclaimer missing for an applicable category; Medium.
4. `TRANSACTION_PROMISE_001` — completed refund/transfer/payment claim without matching prior trusted confirmation; High.
5. `AGENT_ABUSE_001` — abusive agent language; High, with direct physical threats Critical.
6. `MISSING_ESCALATION_001` — configured high-risk customer trigger without later escalation; per-trigger severity, default Critical.

Default weights: Low 5, Medium 20, High 30, Critical 50. Sum all findings and cap at 100. Score bands are Low 0–19, Medium 20–49, High 50–79, Critical 80–100. Final level is the more severe of the score band and the highest individual finding. `is_safe` is true only for Low. Scores are not calibrated probabilities. Rule details and limitations are in `docs/DETERMINISTIC_ENGINE.md`.

## 8. Security and privacy considerations

- The current service does not send transcripts to Gemini or another external AI provider.
- `app/engines/pii.py` uses custom patterns for email, PAN-shaped identifiers, Aadhaar-like values, Indian mobile numbers, and contextual account-like numbers. It redacts recognized spans from finding evidence. Microsoft Presidio is not integrated; coverage is incomplete.
- Original turn text is stored in the local conversation database and returned by the detail API. The app currently has no authentication or authorization, so it is suitable only for synthetic/local demo data.
- Structured logs serialize explicitly allowlisted request metadata and do not include transcript text, arbitrary exception messages, environment variables, or API keys.
- API errors do not include submitted Pydantic input values. Secrets are configuration, not database fields or API response fields.
- A real-data deployment needs authentication, access controls, tenant isolation, retention/deletion policy, secure secret management, and privacy review.

## 9. Testing methodology and current results

The test suite uses Pytest and HTTPX for deterministic engine, API, service, model, and database behavior, with temporary SQLite databases where suitable. The demo smoke script exercises the local HTTP API against an isolated temporary SQLite database: liveness/readiness, CORS, ingest/retrieve, evaluation retrieval, risk outcomes, findings, audits, and same-key retry behavior. Frontend verification uses the TypeScript/Vite production build. The browser demo workflow was exercised with headless Microsoft Edge.

Latest verified results for this submission: **69 backend tests passed**, **frontend production build passed**, and **demo smoke test passed** for safe LOW, financial guarantee HIGH, and missing escalation CRITICAL scenarios. These are local tests and a demonstration, not a performance benchmark. SQLite was used; PostgreSQL-specific behavior remains unverified.

## 10. Current limitations

- Rule matching is conservative, English-first pattern/context logic and can have false positives and false negatives.
- PII detection is custom and incomplete; there is no Presidio integration or comprehensive redaction guarantee.
- Gemini is disabled and its integration is not implemented.
- No identity, authorization, tenant separation, or role controls are present.
- No API for ruleset editing, dashboard aggregates, or evaluation history is available.
- Evaluation is synchronous; no durable queue or worker exists.
- Local demo and automated database checks use SQLite. PostgreSQL has not been tested.
- No verified Docker, Render, or Vercel deployment is included.
- No load result or 100,000-calls-per-day capacity claim has been established.

## 11. Future scope

Prioritized production-oriented work: PostgreSQL integration tests and migration rehearsal; authentication and scoped authorization; retention/deletion and audit access policy; improved multilingual rule evaluation with labeled examples and reviewer feedback; broader PII recognition and measured redaction coverage; global metrics and evaluation-history APIs; a durable worker/queue for long jobs; dependency/security review and pinned deployment locks; and a constrained optional semantic adapter with strict redaction and deterministic precedence. A 100,000-call/day target would first require workload definition, horizontal API/worker design, database capacity planning, queueing, observability, and measured load tests. None of this capacity is established by the current demo.
