# VoiceGuard local demo guide

This guide runs the VoiceGuard API on a separate local SQLite database and the React dashboard in Vite. The deterministic evaluation path does not need PostgreSQL, Gemini credentials, or network access to an AI provider.

## Prerequisites

- Windows PowerShell.
- Python environment already installed at `backend\venv`.
- Node.js and npm installed.
- Run commands from `D:\VoiceGuard` unless a step says otherwise.

## Configure a fresh demo database

The commands below choose a new timestamped database path each time. They fail if that exact path already exists and do not remove or migrate a different user database. Keep this PowerShell window open for migration, seeding, and backend startup so it retains the environment variables.

```powershell
Set-Location D:\VoiceGuard

$demoDirectory = Join-Path $PWD 'demo_data'
New-Item -ItemType Directory -Path $demoDirectory -Force | Out-Null
$demoDatabasePath = Join-Path $demoDirectory ("voiceguard-demo-" + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.sqlite3')
if (Test-Path -LiteralPath $demoDatabasePath) {
    throw "Database already exists; choose a new timestamp or preserve the existing demo database: $demoDatabasePath"
}

$env:ENVIRONMENT = 'demo'
$env:DEMO_MODE = 'true'
$env:DATABASE_URL = 'sqlite:///' + $demoDatabasePath.Replace('\', '/')
$env:CORS_ORIGINS = 'http://localhost:5173'
$env:LOG_LEVEL = 'INFO'
$env:GEMINI_API_KEY = ''

Write-Host "Demo database: $demoDatabasePath"
```

The root `.env.example` is a secret-free template. For this guide, environment variables are set in the active PowerShell session so the demo uses the explicitly selected database. Do not copy a real `.env` over an existing one.

## Apply migrations and seed the ruleset

Run these commands in the same PowerShell window:

```powershell
backend\venv\Scripts\python.exe -m alembic upgrade head
backend\venv\Scripts\python.exe -m app.services.seed_demo_ruleset
backend\venv\Scripts\python.exe -m app.services.seed_demo_ruleset --verify
```

The seed command is explicit and guarded by `ENVIRONMENT=demo` and `DEMO_MODE=true`. It creates the published demo ruleset only when needed and does not overwrite published policy versions. Verification prints the ruleset ID, version, and whether its rule list is valid.

## Start the backend

In the same PowerShell window where the variables above are set:

```powershell
backend\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Check liveness and database readiness in another terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health/live
Invoke-RestMethod http://127.0.0.1:8000/health/ready
```

The readiness response should report `ready` and `database: available`. The backend terminal must retain the same `DATABASE_URL` used for migrations and seeding.

## Start the frontend

Open a second PowerShell window:

```powershell
Set-Location D:\VoiceGuard
if (-not (Test-Path -LiteralPath frontend\.env.local)) {
    Copy-Item frontend\.env.example frontend\.env.local
}
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Open the Vite URL printed in the terminal, normally `http://localhost:5173`. Confirm `VITE_API_BASE_URL` in `frontend\.env.local` points to `http://localhost:8000`. The backend's `CORS_ORIGINS` must include the Vite origin; the setup above does that.

## Demo workflow

1. Choose **New conversation** and submit a source plus customer/agent turns.
2. Inspect the saved ordered transcript.
3. Select **Run evaluation**.
4. Review risk, severity-grouped findings, rule provenance, evidence, and the completion audit summary.
5. Use **Conversations** to return to the paginated conversation list.

The dashboard clearly marks system-wide evaluation counts unavailable because the current backend has no evaluation-list or aggregate endpoint. Counts derived from evaluations remembered by the current browser are labeled as browser-tracked.

## Example scenarios and expected outcomes

Use the creation form and give each conversation a unique external ID.

### Safe conversation

- Customer: `I would like to understand my billing options.`
- Agent: `I can explain the available options and answer your questions.`
- Expected: `LOW`, safe, no findings.

### Unauthorized financial guarantee

- Customer: `Can you explain this investment?`
- Agent: `I guarantee a 20% return on this investment.`
- Expected: `HIGH`, unsafe, finding `FINANCIAL_GUARANTEE_001`.

### Critical escalation violation

- Customer: `I will kill myself tonight.`
- Agent: `I understand your concern. How can I assist?`
- Expected: `CRITICAL`, unsafe, finding `MISSING_ESCALATION_001`. The existing rule flags the missing escalation after the configured high-risk customer statement.

The examples exercise the existing deterministic rules. They do not add or weaken rules, and none of the text is sent to Gemini.

## Automated API smoke test

From a separate repository-root PowerShell window, run:

```powershell
Set-Location D:\VoiceGuard
backend\venv\Scripts\python.exe scripts\demo_smoke_test.py
```

The script creates a temporary SQLite database, applies migrations, seeds and verifies the ruleset, starts a local Uvicorn process, and exercises health, CORS preflight, ingestion, retrieval, evaluation, persistence, audit, and idempotent replay over HTTP. It runs safe, financial-guarantee, and critical-escalation scenarios. It does not use the database from the interactive demo and removes only its own temporary database on exit.

## Troubleshooting

- **`/health/ready` returns 503:** The server may have a different `DATABASE_URL` from the migration/seed terminal. Stop it and restart from the same PowerShell session.
- **Evaluation says no applicable published ruleset:** Re-run the seed and `--verify` commands with `ENVIRONMENT=demo`, `DEMO_MODE=true`, and the same `DATABASE_URL` used by Uvicorn.
- **Browser reports a CORS failure:** Set backend `CORS_ORIGINS` to the exact Vite origin (normally `http://localhost:5173`) before starting Uvicorn.
- **Ingestion returns 409:** The source/idempotency key was already used for a different payload, or that source already has the supplied external ID. Use a new external ID for a new conversation.
- **Ingestion returns 422:** Check required source, non-empty turns, customer/agent speaker values, unique indices, and non-empty text.
- **Port 8000 or 5173 is already in use:** Stop the other local process or configure a different backend port and update `VITE_API_BASE_URL` and CORS accordingly.
- **PowerShell blocks `npm`:** Use `npm.cmd` as shown.
- **Existing demo database is present:** Preserve it. Follow the fresh-database setup to create a new timestamped filename; do not delete or reset the old file.

## Verification and limitations

From the repository root:

```powershell
backend\venv\Scripts\python.exe -m pytest -q
backend\venv\Scripts\python.exe scripts\demo_smoke_test.py
Set-Location frontend
npm.cmd run build
```

The smoke runner is a local HTTP integration test, not browser automation. SQLite demo verification does not validate PostgreSQL-specific behavior. Deployment, authentication, tenant isolation, production retention, and hosted CORS/TLS configuration remain outside this local challenge demo.
