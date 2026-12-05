from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


def error_payload(
    request: Request,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    error: dict[str, Any] = {
        "code": code,
        "message": message,
        "request_id": getattr(request.state, "request_id", None),
    }
    if details:
        error["details"] = details
    return {"error": error}


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    if exc.status_code == 503:
        code, message = "service_unavailable", "A required service is unavailable."
    elif exc.status_code < 500:
        code, message = "http_error", str(exc.detail)
    else:
        code, message = "internal_error", "An internal error occurred."
    return JSONResponse(
        status_code=exc.status_code,
        content=error_payload(request, code, message),
        headers=exc.headers,
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Deliberately omit Pydantic's `input` values because they can contain PII.
    details = [
        {"location": list(error.get("loc", ())), "code": error.get("type", "invalid")}
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content=error_payload(request, "validation_error", "Request validation failed.", details),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content=error_payload(request, "internal_error", "An internal error occurred."),
    )
