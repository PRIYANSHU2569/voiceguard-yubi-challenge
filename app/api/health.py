from time import perf_counter

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import text

router = APIRouter(tags=["health"])


@router.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "alive"}


@router.get("/health/ready")
async def ready(request: Request) -> dict[str, str]:
    engine = request.app.state.database_engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")

    try:
        started = perf_counter()
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        request.app.state.database_check_duration_ms = round((perf_counter() - started) * 1000, 2)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database is unavailable") from exc
    return {"status": "ready", "database": "available"}
