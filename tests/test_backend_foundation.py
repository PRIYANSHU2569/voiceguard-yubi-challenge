import asyncio

import httpx
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.main import create_app


def request(app, method: str, path: str, **kwargs) -> httpx.Response:
    async def send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send())


def test_liveness_does_not_require_database_or_gemini() -> None:
    app = create_app(Settings(database_url=None, gemini_api_key=None, demo_mode=True))

    response = request(app, "GET", "/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}
    assert response.headers.get("x-request-id")


def test_readiness_checks_database_connection() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    app = create_app(Settings(database_url=None), database_engine=engine)

    response = request(app, "GET", "/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "available"}
    engine.dispose()


def test_readiness_returns_consistent_error_if_database_is_not_configured() -> None:
    app = create_app(Settings(database_url=None))

    response = request(app, "GET", "/health/ready")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"
    assert response.json()["error"]["request_id"]


def test_cors_uses_comma_separated_environment_setting() -> None:
    app = create_app(Settings(cors_origins="https://one.example, https://two.example"))

    response = request(
        app,
        "OPTIONS",
        "/health/live",
        headers={"Origin": "https://two.example", "Access-Control-Request-Method": "GET"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://two.example"
