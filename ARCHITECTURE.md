# VoiceGuard Architecture

## 1. Purpose and scope

VoiceGuard evaluates voice-agent conversations against safety rules and system invariants. The initial product is an auditable evaluation service with a React dashboard, not a live voice gateway. It accepts conversation turns or imported transcripts, runs deterministic checks, optionally asks Google Gemini for bounded semantic analysis, stores results and audit evidence, and exposes findings to users.

This document specifies intended architecture only. It does not create application modules, migrations, containers, or frontend functionality. Existing directories are retained. The repository currently has both `app/` (with `api/`, `core/`, `engines/`, `models/`, `schemas/`, `services/`, `utils/`) and `backend/venv/`; implementation should use the existing root `app/` as the Python package unless the team later deliberately standardizes another layout. Keep virtual environments out of source control and container images.

## 2. Goals and design decisions

- Deterministic safety rules are the authoritative source for hard safety decisions. Gemini is optional and advisory; a model response can add a finding or context, but cannot clear, downgrade, or suppress a critical deterministic violation.
- The full deterministic pipeline works with no Gemini key, no network access, and in demo mode. Model unavailability, timeout, malformed output, or quota errors degrade to deterministic-only evaluation and are recorded as such.
- Redact sensitive information before any content leaves the service for Gemini. Apply Microsoft Presidio recognizers plus custom validators; retain original source content only in the local database according to the configured retention policy. Avoid logging raw transcripts or PII.
- Ingestion is idempotent. Stable source identifiers and/or an idempotency key prevent duplicate conversations and turns on retries. A conflicting retry is rejected or reported as a conflict rather than silently mutating prior content.
- Every completed evaluation has an audit record, created in the same database transaction as the completed evaluation result. Failed or interrupted attempts may have attempt records but are not marked completed.
- Use PostgreSQL as the system of record and SQLAlchemy for persistence. Pydantic validates API input/output and configuration. Version rulesets, redaction configuration, prompts, and evaluation pipeline so findings can be reproduced.
- Pin all direct and transitive dependencies in deployment lock artifacts before release. The current root `requirements.txt` has exact pins for many packages, but must be reviewed for completeness, environment markers, security updates, and a reproducible lock workflow.

## 3. System context and data flow

```mermaid
flowchart LR
  U[Reviewer] --> FE[React TypeScript SPA<br/>Vercel]
  FE --> API[FastAPI service<br/>Render]
  API --> ING[Validate and normalize]
  ING --> DB[(PostgreSQL)]
  API --> PIPE[Evaluation orchestrator]
  PIPE --> DET[Deterministic rule engine]
  PIPE --> PII[Presidio and custom redaction]
  PII --> GEM[Optional Gemini adapter]
  DET --> MERGE[Policy merge and scoring]
  GEM --> MERGE
  MERGE --> DB
  MERGE --> AUD[Immutable evaluation audit record]
  API --> FE
```

1. Client submits a conversation or dataset import with a source/idempotency key.
2. API validates schema, authorization, size/format limits, normalizes turns, and checks idempotency.
3. API persists the conversation and turns; import-level validation issues are returned as structured errors.
4. Evaluation orchestration snapshots the selected ruleset and configuration, then runs deterministic checks.
5. Redaction creates a transient minimized copy for the optional Gemini adapter. The original is never included in provider requests. Store redaction metadata and the safe request/response metadata needed for audit; do not store unnecessary model prompt copies.
6. Merge applies deterministic precedence and produces findings, severity, and an overall status. Gemini can only contribute explicitly typed advisory findings; deterministic critical findings remain critical regardless of model output.
7. In one transaction, persist the completed evaluation, findings, and audit record. API returns an evaluation identifier and summary.
8. Frontend queries paginated results and aggregates for the dashboard. Export endpoints apply authorization and redact sensitive data by default.

Initial implementation can run evaluation synchronously for small requests. Put a queue/worker behind the same orchestration interface when execution time or throughput requires it; the API contract should support `queued`, `running`, `completed`, and `failed` statuses from the start.

## 4. Database model

Use UUID primary keys, UTC timestamps, explicit foreign keys, check constraints, indexes for common filters, and SQLAlchemy migrations (recommended: Alembic). JSONB is suitable for versioned rule configuration and provider metadata, but core queryable fields remain typed columns. Never treat JSON payloads as a replacement for relational ownership and integrity.

| Table                | Important columns                                                                                                                                                                              | Relationships and purpose                                                                                                                                                                                      |
| -------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `users`              | `id`, `email`, `display_name`, `role`, `created_at`, `disabled_at`                                                                                                                             | Optional for initial single-user/demo deployment; owns API keys and authored rulesets.                                                                                                                         |
| `api_keys`           | `id`, `user_id`, `token_hash`, `label`, `created_at`, `last_used_at`, `revoked_at`                                                                                                             | Many-to-one `users`; store only a one-way token hash.                                                                                                                                                          |
| `conversations`      | `id`, `external_id`, `idempotency_key`, `content_hash`, `source`, `metadata_json`, `created_at`, `ingested_at`, `retention_until`                                                              | One-to-many turns and evaluations. Unique `(source, external_id)` when supplied; unique idempotency key in its defined client/tenant scope. Hash detects conflicting retries.                                  |
| `conversation_turns` | `id`, `conversation_id`, `turn_index`, `speaker`, `text`, `timestamp`, `metadata_json`                                                                                                         | Many-to-one conversation; unique `(conversation_id, turn_index)`. Keep ordered turn records.                                                                                                                   |
| `rulesets`           | `id`, `name`, `version`, `status`, `rules_json`, `created_by`, `created_at`, `published_at`                                                                                                    | One-to-many evaluations; published versions immutable. Unique `(name, version)`.                                                                                                                               |
| `evaluations`        | `id`, `conversation_id`, `ruleset_id`, `status`, `overall_status`, `score`, `pipeline_version`, `gemini_status`, `started_at`, `completed_at`, `error_code`                                    | Many-to-one conversation and ruleset; one-to-many findings and audit records. Include deterministic-only state explicitly.                                                                                     |
| `findings`           | `id`, `evaluation_id`, `rule_id`, `source` (`deterministic`/`gemini`), `severity`, `category`, `turn_index`, `evidence`, `explanation`, `confidence`, `created_at`                             | Many-to-one evaluation. Evidence is minimized/redacted; include provenance and deterministic rule reference. Model findings cannot claim to negate a deterministic finding.                                    |
| `evaluation_audits`  | `id`, `evaluation_id`, `event_type`, `actor_id`, `pipeline_version`, `ruleset_version`, `redaction_summary_json`, `gemini_model`, `provider_request_id`, `decision_summary_json`, `created_at` | One-to-one final completion audit per completed evaluation; optionally multiple append-only lifecycle events. Unique constraint on final completion event/evaluation. No raw secrets or unredacted transcript. |
| `ingestion_records`  | `id`, `source`, `idempotency_key`, `payload_hash`, `conversation_id`, `status`, `received_at`, `completed_at`, `error_code`                                                                    | Tracks import/retry results. Unique `(source, idempotency_key)` and nullable FK to conversation.                                                                                                               |

Relationships: `conversations 1:N conversation_turns`; `conversations 1:N evaluations`; `rulesets 1:N evaluations`; `evaluations 1:N findings`; `evaluations 1:N evaluation_audits` (enforce exactly one completion audit for each completed evaluation); `users 1:N api_keys`; `users 1:N rulesets` through creator; `ingestion_records N:1 conversations` when accepted. Use `ON DELETE RESTRICT` for evaluated records and audit history. Data deletion should follow an explicit retention/deletion workflow that preserves referential integrity and required audit policy.

## 5. Backend module responsibilities

Map these responsibilities onto the existing `app/` package. Keep HTTP routing thin and business logic framework-independent where practical.

| Existing/intended module    | Responsibility                                                                                                                                        |
| --------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `app/main.py` (to be added) | FastAPI application factory, lifespan, middleware, router registration, health endpoints.                                                             |
| `app/api/`                  | Versioned routers, request/response mapping, status codes, pagination, auth dependencies. No rule logic in handlers.                                  |
| `app/core/`                 | Settings, logging/redaction-safe logging, database session setup, security, exception mapping, feature flags, version constants.                      |
| `app/models/`               | SQLAlchemy entities and relational constraints.                                                                                                       |
| `app/schemas/`              | Pydantic request/response models and validation constraints.                                                                                          |
| `app/services/`             | Ingestion/idempotency, conversation normalization, evaluation orchestration, result aggregation, audit persistence, export/report services.           |
| `app/engines/`              | Deterministic rules, PII detection/redaction adapters, Gemini adapter, safe-output parsing, policy merge. Interfaces should permit no-op/mock Gemini. |
| `app/utils/`                | Small shared utilities only; avoid hiding business policy in generic helpers.                                                                         |
| `alembic/` (to be added)    | Database schema migrations and migration configuration.                                                                                               |

Evaluation service should depend on interfaces such as `RuleEngine`, `Redactor`, and optional `SemanticEvaluator`. Configuration selects Gemini availability; deterministic evaluation has no dependency on Gemini initialization. Gemini adapter enforces timeout, bounded retries for transient failures, token/input limits, structured output schema, and records model/version/latency without exposing secrets.

## 6. Frontend module responsibilities

The `frontend/` folder is the React + TypeScript + Tailwind CSS SPA. Organize around feature boundaries and typed API services.

- `src/app/`: route definitions, app shell, global providers, auth state, error boundary.
- `src/features/conversations/`: ingestion form, conversation list/detail, turn timeline, import validation feedback.
- `src/features/evaluations/`: run/status view, findings list, severity and source labels, deterministic-vs-AI provenance, evaluation detail.
- `src/features/dashboard/`: summary cards and Recharts visualizations for trends, categories, severities, and evaluation outcomes; show empty/demo states clearly.
- `src/features/rules/`: read-only ruleset/version view initially; rule editing only after server-side authorization/versioning exists.
- `src/components/`: accessible reusable controls, tables, filters, loading/error states.
- `src/lib/api/`: typed HTTP client, schemas, pagination, cancellation, API error handling. Do not call Gemini from the browser.
- `src/lib/demo/`: bundled synthetic fixtures and deterministic demo adapter when API is absent/unconfigured. Label simulated results as demo data and never imply a live Gemini call.
- `src/styles/`: Tailwind setup and design tokens.

The frontend displays findings as the backend's canonical decision. It must not recalculate severity or hide critical findings. Charts use server aggregates or clearly bounded client-side aggregation over retrieved results.

## 7. API contract (versioned under `/api/v1`)

Use JSON, Pydantic validation, consistent error shape (`code`, `message`, optional field errors and request ID), request IDs, bounded pagination (`limit`, `cursor`), and OpenAPI documentation. All write routes require an idempotency key or stable external source identity where retries can create records. Apply authentication and authorization before exposing non-demo data.

| Method and path                                            | Purpose                                                                                                                                      |
| ---------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /health/live`                                         | Process liveness; no dependency checks.                                                                                                      |
| `GET /health/ready`                                        | Readiness including database connectivity; report Gemini as optional capability, not a readiness requirement.                                |
| `GET /api/v1/config`                                       | Public client capability flags: demo mode, Gemini enabled, supported import formats; never return secrets.                                   |
| `POST /api/v1/conversations`                               | Create one normalized conversation; `Idempotency-Key` supported; returns existing resource for identical retry.                              |
| `POST /api/v1/conversations:batch`                         | Batch ingestion with per-item results, limits, and partial failure semantics.                                                                |
| `POST /api/v1/imports`                                     | Import JSON/CSV transcript payload or an uploaded file (strict size/type limits); returns import/ingestion ID.                               |
| `GET /api/v1/imports/{import_id}`                          | Import status and item errors.                                                                                                               |
| `GET /api/v1/conversations`                                | Filter and paginate conversations by source/date/status.                                                                                     |
| `GET /api/v1/conversations/{conversation_id}`              | Conversation metadata and ordered turns; redact output according to role/policy.                                                             |
| `DELETE /api/v1/conversations/{conversation_id}`           | Retention-policy deletion request; audit actor/action, restrict if policy disallows.                                                         |
| `POST /api/v1/conversations/{conversation_id}/evaluations` | Start evaluation using a ruleset and optional `use_gemini`; Gemini may be disabled server-side. Idempotent by client key plus configuration. |
| `GET /api/v1/evaluations`                                  | Paginated evaluation history/filter.                                                                                                         |
| `GET /api/v1/evaluations/{evaluation_id}`                  | Status, summary, provenance, findings, and audit summary.                                                                                    |
| `GET /api/v1/evaluations/{evaluation_id}/findings`         | Paginated findings with source/severity/category filters.                                                                                    |
| `GET /api/v1/evaluations/{evaluation_id}/audit`            | Authorized audit metadata; never returns secrets or raw provider credentials.                                                                |
| `GET /api/v1/dashboard/summary`                            | Aggregate counts and trends for a date range.                                                                                                |
| `GET /api/v1/dashboard/trends`                             | Time-bucketed metrics and rule/severity breakdown for Recharts.                                                                              |
| `GET /api/v1/rulesets`                                     | List ruleset versions/status.                                                                                                                |
| `GET /api/v1/rulesets/{ruleset_id}`                        | Retrieve a ruleset and rule descriptions.                                                                                                    |
| `POST /api/v1/rulesets`                                    | Create draft ruleset, authorized role only.                                                                                                  |
| `POST /api/v1/rulesets/{ruleset_id}/publish`               | Publish immutable version; authorized role only.                                                                                             |
| `GET /api/v1/exports/evaluations`                          | Export filtered, permission-checked evaluation summary; redact sensitive fields by default.                                                  |

For async-compatible operation, evaluation creation returns `202 Accepted` with `evaluation_id` and status; client polls the GET endpoint. Small local/demo runs may complete immediately but keep the response shape consistent. Consider SSE later only if polling is insufficient. Authentication may be lightweight for the challenge demo, but production routes need an explicit identity strategy, role checks, rate limits, CORS allowlists, and tenant scoping if multi-tenant use is introduced.

## 8. Conversation evaluation pipeline

1. **Accept and validate:** enforce request size, supported speakers, turn order, timestamps, and required identity/idempotency values. Reject malformed or over-limit input before persistence.
2. **Normalize and deduplicate:** canonicalize encoding/line endings and turn ordering without semantically rewriting dialogue; compute a stable content hash. For an identical key/hash return the prior ingestion. For same key/different hash return `409 Conflict`.
3. **Persist source:** store conversation and turns transactionally. Preserve provenance (`source`, external ID, import ID) and access policy.
4. **Create evaluation snapshot:** persist `running` evaluation with ruleset ID/version, pipeline version, and requested optional capabilities.
5. **Run deterministic checks:** execute all enabled, versioned rules against the canonical full conversation. Record rule IDs, turn references, evidence spans, severity, and deterministic outcome. Rules must have stable IDs and documented behavior.
6. **Detect and redact PII:** Presidio plus custom validation/recognizers (for example email, phone, account-like identifiers). Produce redacted text and redaction summary. Handle detector failures conservatively: skip external evaluation and mark it unavailable; deterministic evaluation proceeds. Never send raw text to Gemini.
7. **Optional semantic evaluation:** if enabled and configured, send only redacted/minimized content to Gemini with a constrained task, instructions to identify possible semantic concerns, and a strict structured response schema. Treat model output as untrusted input; validate IDs, categories, lengths, and evidence references. Apply timeout and bounded retries. Prompt injection inside the conversation is data, not instruction.
8. **Policy merge:** deterministic findings are authoritative. Model output may add advisory findings; cannot remove/downgrade/mark-safe a deterministic finding or change a hard safety outcome. Conflicting model claims are discarded or retained as non-authoritative annotations. Compute final status/score from deterministic policy and explicit documented aggregation rules.
9. **Atomic completion and audit:** persist findings, final evaluation status, and a completion audit event in one transaction. The audit records ruleset/pipeline versions, deterministic outcome, redaction summary, Gemini attempted/omitted/error state and model identifier, and timestamps. If transaction fails, evaluation is not completed.
10. **Present and export:** APIs return provenance, status, explanation, and timestamps. UI distinguishes deterministic and AI-assisted findings. Export defaults to minimized/redacted content.

## 9. Deterministic safety rules and Gemini responsibilities

### Deterministic layer

Use explicit, version-controlled rules for machine-checkable safety invariants, such as prohibited actions/claims, tool permission boundaries, required confirmations before consequential actions, refusal/consent requirements, escalation triggers, and required disclosure patterns. Define rule metadata: stable ID, version, severity, applicability, input fields, evidence strategy, and regression examples. Prefer structured event/tool-call data over keyword-only transcript matching where available. Rule outcomes must be explainable and repeatable for identical inputs and rule versions.

Critical violation policy is monotonic: once a deterministic critical violation is present, it remains critical in the final evaluation. AI output cannot set a rule to pass, lower its severity, erase its evidence, or alter the critical status. Only a deliberate human-authored ruleset change and a new evaluation can produce a different result.

### Gemini layer

Gemini is an optional semantic assistant for ambiguity, context, and candidate findings that deterministic rules cannot reliably infer. It does not decide whether a deterministic invariant passed, execute tools, authorize actions, or provide the final critical safety verdict. It receives redacted/minimized text, returns schema-constrained advisory findings, and is treated as fallible/untrusted. Record model name/version, request metadata, outcome and latency. Never make the service's safety baseline or demo availability dependent on a successful provider call.

## 10. System invariants

These invariants should be encoded in service logic, schema constraints, and automated tests:

1. A deterministic critical violation cannot be removed, downgraded, or marked safe by Gemini or any AI-derived output.
2. Gemini disabled, absent, timed out, or failing still yields a valid deterministic evaluation result.
3. No unredacted sensitive conversation content is sent to an external AI provider.
4. Every `completed` evaluation has exactly one completion audit record linked to it.
5. Completion status, findings, and completion audit are committed atomically; no partially completed result is visible as complete.
6. Repeating an ingestion with the same idempotency scope and same canonical payload creates no duplicate conversation/turns.
7. Reusing an idempotency key with a different payload cannot silently overwrite the original ingestion.
8. A conversation's turn indices are unique and ordered within that conversation.
9. A completed evaluation references an immutable ruleset version and pipeline version.
10. Gemini output is schema-validated, size-limited, provenance-labeled, and never trusted as executable instructions or SQL.
11. Deterministic rule execution is reproducible for the same normalized input and ruleset/pipeline versions.
12. Secrets (API keys, database credentials, Gemini keys) are never returned by configuration, API responses, logs, or audit payloads.
13. Demo mode can ingest/evaluate synthetic fixtures with no external credentials or network provider dependency; demo output is clearly labeled.
14. User-facing and exported evidence follows authorization and redaction policy; unauthorized callers cannot access another scope's conversations or evaluations.
15. Evaluation failure is represented as failed/unavailable and never misreported as a pass.

## 11. Testing and benchmarking strategy

Tests are planned, not run as part of this architecture-only task. Use Pytest and HTTPX for unit, service, and API coverage; use isolated PostgreSQL for integration tests when testing SQL-specific behavior.

- **Unit:** deterministic rule truth tables and boundary cases; policy merge precedence; PII recognizer/redaction cases; Gemini response parser and failure modes; normalization/hash/idempotency; score/status calculation.
- **Property/invariant:** critical findings are monotonic under arbitrary Gemini output; repeated same-key ingestion is stable; malformed model output never changes deterministic result; completed state always links to audit.
- **API integration:** validation, auth, pagination, imports, conflict semantics, database transactions, error mapping, health/readiness with Gemini absent, and redacted export.
- **Privacy/security:** assert provider adapter receives redacted strings only; scan logs/errors for fixture secrets; test prompt injection as untrusted transcript content; enforce file/type/size and rate limits.
- **Frontend:** typed API behavior, loading/error/empty states, provenance and critical display, accessible charts/filters, demo labeling. Use a frontend test runner chosen during implementation.
- **End-to-end:** seeded synthetic conversations cover safe behavior, critical violations, ambiguous semantic concerns, PII, provider outage, and deterministic-only demo flow.
- **Locust benchmarks:** define repeatable scenarios for ingestion, evaluation polling, list/filter, and dashboard aggregates. Record throughput, p50/p95 latency, error rate, database query load, and memory under fixed dataset/concurrency. Compare deterministic-only vs optional-Gemini latency separately. Set service objectives only after baseline measurements; never count a provider outage fallback as a safety pass.
- Store benchmark scenarios and synthetic fixtures under existing `benchmarks/` and `datasets/`; do not benchmark with real PII.

## 12. Docker and deployment architecture

### Local development

Add a Docker Compose configuration later with `api`, `postgres`, and optional `web` services. PostgreSQL uses a persistent named volume, health check, and non-default local credentials from an ignored `.env`; the API waits for database readiness and runs migrations as a controlled startup/release step. Gemini key is optional. Demo mode uses synthetic fixtures and deterministic checks without credentials. Keep `backend/venv` outside images; install from a pinned lock file into a clean image. Add health checks, non-root runtime user, and bounded resource/log settings.

### Challenge/demo deployment

- **Vercel:** build and serve the React SPA; configure its API base URL to the Render service, allow only the deployed origin via backend CORS, and provide a frontend demo state if API credentials/configuration are absent.
- **Render:** deploy the FastAPI container as a web service and PostgreSQL as managed storage. Configure secrets in the platform environment, TLS/database SSL, health probes, migration release command, and persistent backups. Gemini key remains optional. If asynchronous evaluations require reliable work beyond a request, use a separately deployed worker and queue; do not rely on in-process background tasks for durable work.
- Use HTTPS, least-privilege service credentials, secret rotation, structured logs without transcripts, backup/restore checks, and retention controls. Keep development, staging, and production databases separate.

### Production hardening gates

Before real user data: authentication and authorization, tenant isolation if applicable, secure upload handling, request/rate limits, CSRF strategy if cookie auth is used, CORS allowlists, PII retention/deletion policy, audit access controls, dependency scanning, pinned lockfiles and image versions, migration rollback plan, observability/alerts, and tested backup restore. Define privacy/legal basis for transcript retention with the challenge stakeholders.

## 13. Risks and mitigations

- **False positives/negatives from transcript heuristics:** version rules, use structured traces when possible, curate synthetic labeled cases, and expose evidence/provenance for reviewer feedback.
- **Model inconsistency or prompt injection:** model is advisory only, input is redacted, output is schema-validated, and deterministic authority is preserved.
- **PII detector misses:** combine Presidio with custom validators, minimize sent fields, fail closed for external evaluation if redaction fails, and test known formats.
- **Audit/privacy tension:** retain decision metadata rather than unnecessary raw prompts; establish retention, access, and deletion policy before production.
- **Long-running evaluations and provider limits:** asynchronous-compatible API, bounded timeouts/retries, fallback, rate limits, and worker/queue when needed.
- **Dependency drift:** current requirements pins should be converted to reproducible platform-aware locks; patch through reviewed updates and image rebuilds.
- **Demo and production behavior diverge:** share deterministic engine and schemas, while demo fixtures are explicit and clearly distinguished.
- **Existing layout ambiguity:** preserve current `app/` and `backend/venv`; document one source package convention before adding backend code to prevent duplicate app roots.

## 14. Recommended implementation sequence

1. Confirm package/layout convention and data retention/auth assumptions; establish formatting, type-checking, migration, and environment configuration conventions.
2. Audit the existing dependency file, add missing required packages only as needed, and create fully pinned reproducible lock artifacts.
3. Define Pydantic schemas, SQLAlchemy models/constraints, and initial migrations for conversations, turns, rulesets, evaluations, findings, ingestion records, and audits.
4. Implement deterministic rules and a policy merge contract first; write invariant tests before enabling any model path.
5. Implement idempotent ingestion, normalization, audit transaction semantics, and API health/conversation/evaluation endpoints.
6. Add Presidio/custom redaction and prove redaction before provider invocation; then add the optional Gemini adapter with structured output and failure fallback.
7. Build the React API client and core conversation/evaluation views, followed by dashboard charts and explicit demo mode.
8. Add Compose local environment, synthetic seed data, end-to-end coverage, and Locust baseline scenarios.
9. Deploy staging on Render/Vercel, verify migrations, CORS, secrets, health checks, privacy behavior, and backups; then run a controlled challenge demo.
10. Harden production access/retention/observability and establish ongoing dependency update and benchmark review cadence.
