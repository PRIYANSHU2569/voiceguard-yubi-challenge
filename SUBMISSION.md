# Submission Header

- **Problem Number & Title:** Problem 4 - AI Voice Agent Safety & Invariant Verification
- **Candidate Name:** Priyanshu Gupta
- **Institution & Roll Identifier:** VIT Bhopal University - 23BCE10228
- **GitHub Repository Link:**  https://github.com/PRIYANSHU2569/voiceguard-yubi-challenge
- **Target Commit Hash:** 6410ec28b39eb972290fa286c04d6fa99e9da92c

## 1. Problem Definition

Voice agents handle many conversations, making consistent manual review difficult. A transcript may contain a prohibited promise, sensitive-data disclosure, unsupported transaction claim, abusive response, or missed escalation. Teams need repeatable checks and evidence; fluent language alone does not establish safety.

## 2. Solution Approach with Use Case

VoiceGuard stores ordered turns, selects a published ruleset, runs deterministic checks, and returns risk, findings, and an audit summary. A guaranteed investment profit, for example, produces a HIGH, unsafe financial-guarantee finding.

Deterministic checks provide repeatability without AI credentials but have limited language coverage. Gemini is optional in the design but disabled and not called. Evaluation is synchronous in this MVP.

## 3. User Interface Design

The React and TypeScript dashboard supports conversation creation, ordered transcript review, evaluation, and inspection of risk, findings, provenance, and audit details. It includes a paginated list and loading/error states. Unsupported global totals are labeled unavailable; browser-tracked metrics are identified.

## 4. System Architecture & Technical Approach

FastAPI exposes health, conversation, and evaluation endpoints. Pydantic validates schemas; SQLAlchemy persists conversations, turns, rulesets, evaluations, findings, ingestion records, and audits. The local demo uses SQLite, and the frontend has a centralized API client.

Six rules check unauthorized financial guarantees; sensitive information disclosure; missing configured disclaimers; completed transaction claims without trusted confirmation; abusive or threatening agent language; and missing escalation after configured high-risk customer statements.

Default finding weights are Low 5, Medium 20, High 30, and Critical 50; the sum is capped at 100. Score thresholds are 20 for Medium, 50 for High, and 80 for Critical. Final risk is the more severe of the score-based level and highest individual finding. Thus HIGH cannot be reduced by a lower score, Critical remains Critical, and only LOW is safe. Scores are not calibrated probabilities.

## 5. Invariants, Concurrency & Edge Conditions

Ingestion hashes a canonical request and scopes idempotency to source plus key. An identical retry returns the existing conversation; a different payload with the same key conflicts. Conversation, turns, and ingestion record are transactional. Evaluation completion, findings, and completion audit are committed atomically; failed evaluations are not safe. Tests cover rollback, persistence, duplicate keys, risk aggregation, validation, and evidence redaction.

The custom PII detector redacts recognized identifier spans from finding evidence; it is not comprehensive, and original turns remain in the local database. The service checks for a committed winner after a uniqueness conflict, but no PostgreSQL concurrency guarantee is claimed. SQLite was used for verification; PostgreSQL-specific behavior is unverified.

## 6. Empirical Benchmarks & Performance Metrics

The verified backend suite reports **69 passing tests**. The HTTP smoke test covered health/readiness, CORS, ingestion/retrieval, evaluation, findings/audits, and idempotent retry. Scenarios produced safe LOW, financial-guarantee HIGH, and missing-escalation CRITICAL outcomes. The frontend production build passed; the dashboard was exercised in headless Edge.

No quantitative load benchmark has been performed. No latency, throughput, precision, recall, or 100,000-calls-per-day result is claimed.

## 7. Trade-Off Analysis & Scalability Limits

Deterministic rules are explainable but may miss paraphrases or non-English language and may flag false positives. LLM-only evaluation could interpret broader context but adds variability and provider dependency; it is not used here. SQLite is unverified for production concurrency or scale. Synchronous evaluation limits long workloads. Production needs PostgreSQL testing, access controls, measured capacity planning, and likely durable workers, observability, retention controls, and reviewed multilingual rules.

## 8. AI Assistance Audit Log

ChatGPT and Codex assisted with architecture discussion, code review, testing support, and documentation. An earlier AI-generated aggregation implementation classified a HIGH finding with score 30 as MEDIUM overall. Review identified the issue; aggregation now chooses the more severe of score-based risk and highest finding severity. Tests cover HIGH, CRITICAL, multiple/no findings, and score escalation. AI-generated code and decisions were reviewed and tested; the backend suite reports 69 passing tests.
