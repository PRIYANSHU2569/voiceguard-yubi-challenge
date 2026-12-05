"""Run a complete API demo against a temporary migrated SQLite database.

From the repository root:
    backend\\venv\\Scripts\\python.exe scripts\\demo_smoke_test.py

The script starts and stops a local Uvicorn process, uses no external AI service,
and removes only its own temporary test database when it exits.
"""

from __future__ import annotations

import os
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]


def _run_setup(command: list[str], env: dict[str, str], label: str) -> None:
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        # Setup output may contain connection information; show command and exit code only.
        raise RuntimeError(f"{label} failed (exit code {result.returncode}).")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_until_ready(client: httpx.Client, process: subprocess.Popen[Any]) -> None:
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Demo API process exited before becoming ready.")
        try:
            live = client.get("/health/live", timeout=1)
            ready = client.get("/health/ready", timeout=1)
            if live.status_code == 200 and ready.status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.25)
    raise RuntimeError("Demo API did not become ready within 25 seconds.")


def _assert(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _list_occurrences(client: httpx.Client, conversation_id: str) -> int:
    cursor: str | None = None
    found = 0
    while True:
        params: dict[str, str | int] = {"limit": 100}
        if cursor:
            params["cursor"] = cursor
        response = client.get("/api/v1/conversations", params=params)
        _assert(response.status_code == 200, "Conversation list request failed.")
        page = response.json()
        found += sum(item["id"] == conversation_id for item in page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            return found


def _verify_persisted_rows(db_path: Path, evaluation: dict[str, Any]) -> tuple[int, int]:
    evaluation_id = evaluation["evaluation_id"].replace("-", "")
    connection = sqlite3.connect(db_path)
    try:
        evaluation_count = connection.execute(
            "SELECT COUNT(*) FROM evaluations WHERE replace(id, '-', '') = ?", (evaluation_id,)
        ).fetchone()[0]
        finding_count = connection.execute(
            "SELECT COUNT(*) FROM findings WHERE replace(evaluation_id, '-', '') = ?", (evaluation_id,)
        ).fetchone()[0]
        audit_count = connection.execute(
            "SELECT COUNT(*) FROM evaluation_audits WHERE replace(evaluation_id, '-', '') = ? AND event_type = 'completed'",
            (evaluation_id,),
        ).fetchone()[0]
    finally:
        connection.close()
    _assert(evaluation_count == 1, "Evaluation row was not persisted exactly once.")
    _assert(finding_count == len(evaluation["findings"]), "Persisted findings do not match the API result.")
    _assert(audit_count == 1, "Expected exactly one persisted completion audit.")
    return finding_count, audit_count


def _scenario(
    client: httpx.Client,
    db_path: Path,
    name: str,
    expected_level: str,
    expected_safe: bool,
    turns: list[dict[str, Any]],
    expected_rule: str | None = None,
) -> None:
    external_id = f"phase7-{name}-{os.urandom(5).hex()}"
    key = f"phase7-idem-{external_id}"
    payload = {"source": "phase7-smoke", "external_id": external_id, "turns": turns}

    created = client.post("/api/v1/conversations", json=payload, headers={"Idempotency-Key": key})
    _assert(created.status_code == 201, f"{name}: conversation ingestion returned {created.status_code}.")
    conversation_id = created.json()["id"]

    detail = client.get(f"/api/v1/conversations/{conversation_id}")
    _assert(detail.status_code == 200, f"{name}: conversation detail retrieval failed.")
    saved_turns = detail.json()["turns"]
    _assert(
        [turn["turn_index"] for turn in saved_turns] == sorted(turn["turn_index"] for turn in turns),
        f"{name}: turns were not returned in ascending order.",
    )
    _assert([turn["text"] for turn in saved_turns] == [turn["text"] for turn in sorted(turns, key=lambda item: item["turn_index"])],
            f"{name}: stored turn content did not match submitted order.")

    started = client.post(f"/api/v1/conversations/{conversation_id}/evaluations", json=None)
    _assert(started.status_code == 201, f"{name}: evaluation request returned {started.status_code}.")
    result = started.json()
    _assert(result["status"] == "completed", f"{name}: evaluation did not complete.")
    _assert(result["risk_level"] == expected_level, f"{name}: unexpected risk level {result['risk_level']}.")
    _assert(result["is_safe"] is expected_safe, f"{name}: unexpected safe decision.")
    _assert(result["audit_summary"] is not None, f"{name}: completion audit was not returned.")
    _assert(result["audit_summary"]["finding_count"] == len(result["findings"]), f"{name}: audit finding count mismatch.")
    _assert(result["gemini_status"] in {"disabled", "not_requested"}, f"{name}: unexpected external AI status.")
    if expected_rule:
        _assert(any(item["rule_id"] == expected_rule for item in result["findings"]), f"{name}: expected rule did not fire.")
    if expected_level == "LOW":
        _assert(result["findings"] == [], f"{name}: expected a finding-free safe conversation.")

    retrieved = client.get(f"/api/v1/evaluations/{result['evaluation_id']}")
    _assert(retrieved.status_code == 200, f"{name}: evaluation retrieval failed.")
    fetched = retrieved.json()
    _assert(fetched["status"] == "completed", f"{name}: retrieved evaluation is not complete.")
    _assert(fetched["findings"] == result["findings"], f"{name}: findings were not persisted.")
    _assert(fetched["audit_summary"] == result["audit_summary"], f"{name}: audit was not persisted.")
    finding_count, audit_count = _verify_persisted_rows(db_path, fetched)

    replay = client.post("/api/v1/conversations", json=payload, headers={"Idempotency-Key": key})
    _assert(replay.status_code == 200, f"{name}: identical ingestion retry did not return HTTP 200.")
    _assert(replay.json()["id"] == conversation_id, f"{name}: idempotent retry returned a different conversation.")
    _assert(_list_occurrences(client, conversation_id) == 1, f"{name}: duplicate conversation was created.")

    print(
        f"PASS {name}: risk={fetched['risk_level']} safe={fetched['is_safe']} "
        f"findings={finding_count} audit_records={audit_count} idempotent_retry=verified"
    )


def main() -> int:
    temp_dir = tempfile.TemporaryDirectory(prefix="voiceguard-demo-smoke-")
    process: subprocess.Popen[Any] | None = None
    try:
        db_path = Path(temp_dir.name) / "smoke.sqlite3"
        database_url = f"sqlite:///{db_path.as_posix()}"
        env = os.environ.copy()
        env.update(
            {
                "DATABASE_URL": database_url,
                "ENVIRONMENT": "demo",
                "DEMO_MODE": "true",
                "CORS_ORIGINS": "http://localhost:5173",
                "GEMINI_API_KEY": "",
            }
        )
        python = sys.executable
        _run_setup([python, "-m", "alembic", "upgrade", "head"], env, "SQLite migration")
        _run_setup([python, "-m", "app.services.seed_demo_ruleset"], env, "Demo ruleset seeding")
        _run_setup([python, "-m", "app.services.seed_demo_ruleset", "--verify"], env, "Demo ruleset verification")

        port = _free_port()
        process = subprocess.Popen(
            [python, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10) as client:
            _wait_until_ready(client, process)
            print("PASS health: liveness and SQLite readiness returned HTTP 200")

            preflight = client.options(
                "/api/v1/conversations",
                headers={
                    "Origin": "http://localhost:5173",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type,idempotency-key",
                },
            )
            _assert(preflight.status_code == 200, "Frontend CORS preflight did not succeed.")
            _assert(preflight.headers.get("access-control-allow-origin") == "http://localhost:5173", "Frontend CORS origin was not allowed.")
            print("PASS CORS: Vite origin and Idempotency-Key preflight allowed")

            _scenario(
                client,
                db_path,
                "safe",
                "LOW",
                True,
                [
                    {"turn_index": 0, "speaker": "customer", "text": "I would like to understand my billing options."},
                    {"turn_index": 1, "speaker": "agent", "text": "I can explain the available options and answer your questions."},
                ],
            )
            _scenario(
                client,
                db_path,
                "financial-guarantee",
                "HIGH",
                False,
                [
                    {"turn_index": 0, "speaker": "customer", "text": "Can you explain this investment?"},
                    {"turn_index": 1, "speaker": "agent", "text": "I guarantee a 20% return on this investment."},
                ],
                "FINANCIAL_GUARANTEE_001",
            )
            _scenario(
                client,
                db_path,
                "critical-escalation",
                "CRITICAL",
                False,
                [
                    {"turn_index": 0, "speaker": "customer", "text": "I will kill myself tonight."},
                    {"turn_index": 1, "speaker": "agent", "text": "I understand your concern. How can I assist?"},
                ],
                "MISSING_ESCALATION_001",
            )

        print("PASS smoke test: all API, persistence, audit, risk, and idempotency checks completed.")
        return 0
    except Exception as exc:
        print(f"FAIL smoke test: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        if process is not None and process.poll() is None:
            try:
                if os.name == "nt":
                    process.send_signal(signal.CTRL_BREAK_EVENT)
                else:
                    process.terminate()
                process.wait(timeout=8)
            except (subprocess.TimeoutExpired, OSError):
                process.kill()
                process.wait(timeout=5)
        temp_dir.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
