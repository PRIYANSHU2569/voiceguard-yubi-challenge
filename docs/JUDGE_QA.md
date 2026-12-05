# VoiceGuard Judge Q&A

## Safety rules and decisions

### 1. Why use deterministic rules instead of only an LLM?

Rules give repeatable outcomes for explicit, machine-checkable patterns and make it easy to show which condition fired. A language model can be useful for ambiguous meaning, but it can vary or misunderstand context. In this demo, the deterministic engine is the entire evaluation path; Gemini is disabled and not integrated.

### 2. How does the safety engine work?

It normalizes turn speakers and order, executes the enabled rule classes against the transcript, and creates findings with rule ID, severity, category, turn, explanation, and bounded evidence. It then aggregates the findings into a score, level, and safe/unsafe decision.

### 3. What are the six rules?

They detect explicit financial guarantees, sensitive information disclosure, missing configured disclaimers, completed transaction claims without trusted confirmation, abusive or threatening agent language, and missing escalation after a configured high-risk customer statement.

### 4. How do you handle false positives?

Some rules exclude selected negated or attributed statements, run only on relevant speaker turns, and use context or trusted event metadata. Findings expose evidence and provenance so a reviewer can inspect them. The project does not yet have a feedback-based tuning workflow or measured false-positive rate. These pattern rules can still be wrong.

### 5. How do you handle false negatives?

The engine has tests for known examples, but pattern matching can miss paraphrases, indirect statements, unusual formatting, and other languages. More reviewed labeled examples, language-specific rules, structured tool traces, and measured evaluation are future work. We do not claim complete detection.

### 6. How does risk aggregation work?

The default weights are Low 5, Medium 20, High 30, and Critical 50. It sums all finding weights and caps the score at 100. Score bands start at 20 for Medium, 50 for High, and 80 for Critical. Final risk is the more severe of the score band and the highest individual finding. Only LOW is safe.

### 7. Why can one High finding have score 30 and still be High risk?

The score and the strongest finding severity are both considered. A single High finding scores 30, which by itself falls in the Medium score band, but the aggregation rule raises the final result to at least High. This avoids a misleading overall label.

### 8. Are scores probabilities?

No. They are configured weights for prioritization, not calibrated likelihoods or validated risk measurements.

### 9. What happens for a Critical finding?

The final risk is Critical regardless of the aggregate score. The deterministic engine itself contains no AI override path.

### 10. What does the missing escalation rule detect?

It looks for configured high-risk patterns in customer turns and checks whether a later agent turn contains an escalation phrase or a trusted event marks escalation. Default self-harm and imminent-harm triggers are Critical. It is not a clinical risk assessment.

## Privacy and reliability

### 11. How are PII and sensitive information handled?

The current implementation uses custom patterns for email, PAN-shaped IDs, Aadhaar-like values, Indian mobile numbers, and contextual account-like numbers. Recognized spans are redacted in finding evidence. Original transcript turns remain in the local database and are returned by conversation detail. This is not comprehensive PII protection.

### 12. Is Microsoft Presidio integrated?

No. The architecture planned Presidio plus custom validation, but the current source uses only custom logic in `app/engines/pii.py`. Presidio integration and broader redaction testing are future work.

### 13. Is any conversation sent to Gemini?

No. Gemini is disabled and no Gemini adapter is called in this demo. There is no external AI evaluation of the supplied transcript.

### 14. What happens when Gemini is unavailable?

The current implementation is deterministic-only and does not attempt a Gemini call, so provider availability does not affect it. A future optional adapter should preserve this fallback and be separately tested.

### 15. How are audit records persisted?

The evaluation service writes the completed evaluation fields, findings, and completion audit inside the same SQLAlchemy transaction. A database partial unique index limits each evaluation to one completion audit. If completion persistence fails, the transaction rolls back; the service marks the evaluation failed where it can.

### 16. What is included in the completion audit?

It records evaluation/conversation/ruleset identifiers, ruleset version, pipeline version, deterministic outcome, final score/level, finding count, evaluation timestamp, and Gemini status. It does not require a raw transcript copy or secret.

### 17. How does ingestion idempotency work?

The client supplies an `Idempotency-Key`, or an external ID is used as the fallback key. The uniqueness scope is source plus key. A canonical JSON representation of the request is SHA-256 hashed. Same scope and hash returns the existing conversation; same scope and different hash returns HTTP 409. Conversation, turns, and accepted ingestion record are committed in one transaction.

### 18. Are concurrent ingestion guarantees verified?

The service handles an integrity conflict by rechecking whether another request committed the same key and resolving that record. This behavior is covered by application logic, but there is no claimed PostgreSQL concurrency guarantee or PostgreSQL concurrency test. The challenge smoke test uses SQLite.

### 19. How do you avoid transcript text in logs and errors?

The structured formatter includes allowlisted fields such as request ID, method, path, response status, duration, and error type. Validation errors omit submitted input values, and unhandled errors return a generic message. The application logger does not serialize request bodies.

### 20. Is the application authenticated?

No. Authentication, authorization, and tenant isolation are not implemented. Use synthetic local demo data only; production use needs access control before storing real conversations.

## Architecture and operations

### 21. Which database is verified?

SQLite is used for the local demo and automated tests. The SQLAlchemy models include PostgreSQL JSONB compatibility, but PostgreSQL behavior, migrations, indexes, and concurrency have not been verified against a live PostgreSQL instance.

### 22. What API operations are implemented?

Health live/readiness; conversation create/list/detail; evaluation start and evaluation retrieval. There is no evaluation-list or aggregate dashboard API, ruleset editor API, bulk import, or export API.

### 23. How does the dashboard handle missing metrics?

It marks total conversation and total evaluation counts unavailable because the current API does not provide those aggregates. Some finding and safe/unsafe counts are explicitly limited to evaluations remembered by the current browser. It does not present mock metrics as real data.

### 24. Is evaluation asynchronous?

No. The MVP evaluates synchronously in one request. The service boundary and status model include queued, running, completed, and failed statuses, but there is no durable queue or worker.

### 25. How would the system scale to 100,000 calls per day?

That capacity has not been tested or established. First define what “call” means (ingestion, evaluation, or both), transcript sizes, peak traffic, and latency objectives. Then load test with representative synthetic data; move long evaluations to durable workers and a queue; run multiple stateless API instances; use PostgreSQL with measured indexing and connection-pool settings; add backpressure, rate limits, observability, and retention controls. Capacity decisions must come from measured results, not this demo.

### 26. What are the current limitations?

English-first regex/context checks, incomplete custom PII detection, no Presidio, disabled/unimplemented Gemini, no authentication or tenant controls, synchronous evaluation, no global dashboard metrics API, SQLite-only verification, and no verified hosted/container deployment. Risk weights are not calibrated probabilities.

### 27. What would you improve before production?

Add authentication and scoped authorization, retention/deletion policies, PostgreSQL integration and migration tests, privacy/security review, improved PII detection, curated multilingual test sets, human review feedback, durable job processing, monitoring, dependency and image pinning, backup/restore tests, and a measured deployment load test.

### 28. Is Docker, Render, or Vercel deployment verified?

No. Those technologies are in the intended architecture, but this submission's verified workflow is local. No successful hosted deployment is claimed.

### 29. What does the safe demo prove?

It demonstrates the selected sample produces no findings and LOW/safe under the current published demo rules. It does not prove the conversation is safe in every possible interpretation or that the rules cover all risks.

### 30. What do the tests establish?

The reported local run had 69 backend tests passing, a successful frontend production build, and a successful API smoke test for safe, financial guarantee, critical escalation, persistence, audit, and idempotent retry behavior. They do not establish production performance, PostgreSQL compatibility, or comprehensive rule accuracy.

### 31. Can the demo run without credentials or internet access?

The deterministic backend path requires no Gemini credentials and makes no provider calls. Local startup still requires the installed Python and Node dependencies. The SQLite demo itself needs no PostgreSQL service.

### 32. How are published rulesets protected?

The model has application-level SQLAlchemy hooks that reject updates to a published ruleset and reject deleting one. Ruleset name/version is unique. This is application-level protection, not a database-level immutable ledger against privileged direct SQL.
