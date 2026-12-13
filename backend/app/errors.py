"""One error shape for every failure: {"code": "...", "message": "<Korean sentence for the user>"}."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def not_found(what: str = "곡") -> ApiError:
    return ApiError(404, "not_found", f"{what}을(를) 찾을 수 없습니다. 이미 삭제되었을 수 있습니다.")


_DEFAULT_MESSAGES = {
    404: ("not_found", "요청한 주소를 찾을 수 없습니다."),
    405: ("method_not_allowed", "이 주소에서는 지원하지 않는 요청입니다."),
}


def _body(code: str, message: str) -> dict:
    return {"code": code, "message": message}


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return JSONResponse(_body(exc.code, exc.message), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        return JSONResponse(_body("invalid_request", "요청 값이 올바르지 않습니다."), status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        code, message = _DEFAULT_MESSAGES.get(
            exc.status_code, ("error", "요청을 처리하지 못했습니다.")
        )
        return JSONResponse(_body(code, message), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception):
        return JSONResponse(
            _body("internal_error", "서버에서 문제가 생겼습니다. 잠시 뒤 다시 시도해 주세요."),
            status_code=500,
        )
