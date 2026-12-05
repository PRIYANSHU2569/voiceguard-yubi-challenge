# Conversation ingestion and demo ruleset

## Ingestion API

`POST /api/v1/conversations` accepts JSON with a source, optional external ID and metadata, and 1–500 turns. Each turn has a unique non-negative `turn_index`, a supported speaker (`customer`, `user`, `caller`, `human`, `agent`, `assistant`, or `bot`), non-blank text of at most 10,000 characters, and optional timestamp and metadata. Canonicalized payloads are limited to 1 MiB. Turns are persisted and returned in ascending `turn_index` order.

Provide an `Idempotency-Key` header. For clients with a stable `external_id`, that value is used as the key when the header is omitted. Requests without either value are rejected. Idempotency is scoped to the exact source identifier. A retry with the same key and canonical payload returns the existing conversation (`200`); a changed payload returns `409`. An external ID is independently unique within its source. A new ingestion returns `201`.

The endpoint accepts only untrusted participant and agent speaker labels. It does not accept `system` or `tool` turns: the deterministic engine treats those roles as trusted structured events, and allowing clients to submit them could forge safety authorization/confirmation signals.

`GET /api/v1/conversations` supports `limit` (1–100, default 50), `cursor` (the last returned conversation UUID), and optional `source`. It returns `next_cursor` when another page is available. `GET /api/v1/conversations/{conversation_id}` returns a conversation and its ordered turns. Neither response includes idempotency keys or content hashes.

Conversation data is stored locally. This API does not call Gemini or any other external service, and request/response logs exclude transcript content.

## Explicit demo ruleset seed

The application does not seed policy data at startup. Apply the database migrations first, then configure a development/demo `.env` with `ENVIRONMENT=development` (or `dev`, `test`, `demo`), `DEMO_MODE=true`, and a valid `DATABASE_URL`. Run from the repository root:

```powershell
backend\venv\Scripts\python.exe -m app.services.seed_demo_ruleset
backend\venv\Scripts\python.exe -m app.services.seed_demo_ruleset --verify
```

The command creates one published `voiceguard-demo` ruleset only when explicitly invoked. It includes the six current deterministic rule IDs and uses default engine policy settings. A marked existing demo ruleset is left untouched; an existing unmarked ruleset is preserved and a higher version is created. Seeding is refused unless demo mode and a non-production environment are configured. Do not run it in production.
