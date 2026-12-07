"""Return and document a single error format for the JSON API."""

from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from pyarrow import ArrowException
from starlette.exceptions import HTTPException

from backend.errors import WorkspaceError


class ErrorDetail(BaseModel):
    code: str
    message: str
    field: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


def error_responses(*statuses: int) -> dict:
    return {
        status: {"model": ErrorResponse, "description": HTTPStatus(status).phrase}
        for status in statuses
    }


def failure(status: int, code: str, message: str, **details: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, **details}}, status_code=status)


def register(app: FastAPI) -> None:
    @app.exception_handler(WorkspaceError)
    def workspace_error(_request: Request, error: WorkspaceError) -> JSONResponse:
        return failure(error.status, error.code, str(error), **({"field": error.field} if error.field else {}))

    @app.exception_handler(RequestValidationError)
    def invalid_request(_request: Request, error: RequestValidationError) -> JSONResponse:
        issue = error.errors()[0]
        field = ".".join(map(str, issue["loc"][1:]))
        return failure(422, "invalid_request", issue["msg"], **({"field": field} if field else {}))

    @app.exception_handler(HTTPException)
    def http_error(_request: Request, error: HTTPException) -> JSONResponse:
        try:
            code = HTTPStatus(error.status_code).name.lower()
        except ValueError:
            code = "http_error"
        return JSONResponse(
            {"error": {"code": code, "message": str(error.detail)}},
            status_code=error.status_code,
            headers=error.headers,
        )

    @app.exception_handler(FileNotFoundError)
    def artifact_missing(_request: Request, _error: FileNotFoundError) -> JSONResponse:
        return failure(404, "artifact_missing", "파이프라인 산출물 파일이 없습니다.")

    @app.exception_handler(ArrowException)
    def invalid_artifact(_request: Request, _error: ArrowException) -> JSONResponse:
        return failure(422, "invalid_dataset", "처리된 Parquet을 읽을 수 없습니다.")
