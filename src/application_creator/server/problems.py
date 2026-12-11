"""失敗の形（docs/api.md#rules）：すべての失敗を Problem Details（application/problem+json）に code を付けて返す。

サーバーの失敗（500）は、例外の文を答えに出さず、記録（ログ）にだけ残す。
"""

import logging
from collections.abc import Callable, Mapping
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from application_creator.server.schemas import ErrorCode, Problem

PROBLEM_JSON = "application/problem+json"
CODE_OF: dict[int, ErrorCode] = {
    400: "validation_failed",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    422: "validation_failed",
}
log = logging.getLogger("application_creator.server")


class ApiError(Exception):
    """API の失敗。status と code と、人に見せる detail。"""

    def __init__(
        self, status: int, detail: str, code: ErrorCode | None = None, headers: Mapping[str, str] | None = None
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail
        self.code: ErrorCode = code or CODE_OF.get(status, "internal")
        self.headers = headers


def problem(
    request: Request,
    status: int,
    detail: str,
    code: ErrorCode | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body = Problem(
        title=HTTPStatus(status).phrase,
        status=status,
        detail=detail,
        instance=request.url.path,
        code=code or CODE_OF.get(status, "internal"),
    )
    return JSONResponse(body.model_dump(), status_code=status, media_type=PROBLEM_JSON, headers=headers)


def _validation_detail(exc: RequestValidationError) -> str:
    parts = []
    for err in exc.errors()[:5]:
        where = ".".join(str(x) for x in err.get("loc", ()))
        parts.append(f"{where}: {err.get('msg', '')}")
    return "送った中身が型に合わない（" + "；".join(parts) + "）"


def install(app: FastAPI, page: Callable[[Request], Response | None] | None = None) -> None:
    """アプリに、失敗を Problem Details にする受け手を付ける。

    page は、どの道にも当たらなかった（404）ときに画面を返すもの。None を返せば Problem にする。
    """

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        return problem(request, exc.status, exc.detail, exc.code, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return problem(request, 422, _validation_detail(exc), "validation_failed")

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> Response:
        if exc.status_code == 404 and page is not None and (screen := page(request)) is not None:
            return screen
        detail = exc.detail if isinstance(exc.detail, str) else HTTPStatus(exc.status_code).phrase
        return problem(request, exc.status_code, detail, headers=exc.headers)  # 405 の Allow など

    @app.exception_handler(Exception)
    async def crashed(request: Request, exc: Exception) -> JSONResponse:
        log.exception("API の操作が落ちた（%s %s）", request.method, request.url.path, exc_info=exc)
        return problem(request, 500, "サーバーで失敗した。記録を見る", "internal")
