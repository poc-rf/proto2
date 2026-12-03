"""Map workspace and artifact failures to web response contracts."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pyarrow import ArrowException

from backend.errors import WorkspaceError


def register(app: FastAPI) -> None:
    @app.exception_handler(WorkspaceError)
    def workspace_error(_request: Request, error: WorkspaceError) -> JSONResponse:
        return JSONResponse(
            {"error": {"code": error.code, "message": str(error)}}, status_code=error.status
        )

    @app.exception_handler(FileNotFoundError)
    def artifact_missing(_request: Request, _error: FileNotFoundError) -> JSONResponse:
        return JSONResponse(
            {"error": {"code": "artifact_missing", "message": "파이프라인 산출물 파일이 없습니다."}},
            status_code=404,
        )

    @app.exception_handler(ArrowException)
    def invalid_artifact(_request: Request, _error: ArrowException) -> JSONResponse:
        return JSONResponse(
            {"error": {"code": "invalid_dataset", "message": "처리된 Parquet을 읽을 수 없습니다."}},
            status_code=422,
        )
