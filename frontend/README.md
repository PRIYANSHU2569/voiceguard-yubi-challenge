# VoiceGuard frontend

React, TypeScript, Vite, and Tailwind CSS dashboard for the existing VoiceGuard API.

## Local startup

For the safest reproducible setup, follow [`docs/DEMO_GUIDE.md`](../docs/DEMO_GUIDE.md). It uses a new local SQLite database and keeps the same environment for migrations, seeding, and backend startup.

For an already configured backend, run from the repository root:

```powershell
backend\venv\Scripts\python.exe -m alembic upgrade head
backend\venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

For an empty demo database, seed the published deterministic ruleset as documented in `docs/CONVERSATION_INGESTION.md`.

In a second terminal, avoid replacing a local `.env.local` if it already exists:

```powershell
cd frontend
if (-not (Test-Path -LiteralPath .env.local)) { Copy-Item .env.example .env.local }
npm.cmd ci
npm.cmd run dev
```

Set `VITE_API_BASE_URL` in `.env.local` to the backend origin (the example uses `http://localhost:8000`). Configure the backend `CORS_ORIGINS` value to include the frontend origin, normally `http://localhost:5173` for Vite development.

Build for production with `npm.cmd run build`; preview the generated `dist/` build with `npm.cmd run preview`.

## API coverage and metric scope

The dashboard uses the existing conversation list/detail, ingestion, evaluation start, and evaluation retrieval endpoints. The backend currently has no evaluation-list or dashboard aggregate route and the conversation list has no total count. Accordingly, global totals are shown as unavailable; evaluation counts and findings are labeled as limited to evaluation records remembered by this browser. The frontend does not use fixture or mock evaluation data.

Completed evaluation IDs are stored in browser local storage so the UI can retrieve their actual API results after a reload. Transcript text is submitted to and retrieved from the configured VoiceGuard backend only. The frontend does not call Gemini.
