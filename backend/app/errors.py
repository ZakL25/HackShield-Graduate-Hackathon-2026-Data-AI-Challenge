"""Errors exposed by the shared API."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from backend.claimlens.schemas import ErrorEnvelope, ErrorInfo


class ApiError(Exception):
    def __init__(
        self, status: int, code: str, message: str, details: dict | None = None
    ):
        super().__init__(message)
        self.status = status
        self.info = ErrorInfo(code=code, message=message, details=details or {})


def install_error_handlers(app: FastAPI):
    @app.exception_handler(ApiError)
    async def domain_error(_request: Request, error: ApiError):
        return JSONResponse(
            ErrorEnvelope(error=error.info).model_dump(mode="json"),
            status_code=error.status,
        )

    @app.exception_handler(RequestValidationError)
    async def request_error(_request: Request, error: RequestValidationError):
        details = [
            {"path": list(item["loc"]), "message": item["msg"], "type": item["type"]}
            for item in error.errors()
        ]
        return await domain_error(
            _request,
            ApiError(
                422, "invalid_request", "Paramètres invalides.", {"fields": details}
            ),
        )

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, error: HTTPException):
        return await domain_error(
            _request, ApiError(error.status_code, "http_error", str(error.detail))
        )

    @app.exception_handler(Exception)
    async def internal_error(_request: Request, _error: Exception):
        return await domain_error(
            _request,
            ApiError(500, "internal_error", "Une erreur interne est survenue."),
        )
