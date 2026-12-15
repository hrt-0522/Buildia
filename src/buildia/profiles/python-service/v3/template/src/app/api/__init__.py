"""HTTP の道（FastAPI）。受けて、領域とつなぎを呼び、返すだけ。

失敗は Problem Details（RFC 9457）で返す。どの道も、根のスパンを 1 つ出す（名前は「メソッド 道の型」）。
"""

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import Status, StatusCode
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from app import SERVICE_NAME, __version__, domain, telemetry

PROBLEM = "application/problem+json"


class Problem(BaseModel):
    type: str = "about:blank"
    title: str
    status: int
    detail: str = ""
    code: str


def problem(status: int, code: str, title: str, detail: str = "") -> JSONResponse:
    body = Problem(title=title, status=status, detail=detail, code=code)
    return JSONResponse(body.model_dump(), status_code=status, media_type=PROBLEM)


PROBLEM_RESPONSES: dict[int | str, dict[str, object]] = {
    "4XX": {"model": Problem, "content": {PROBLEM: {}}, "description": "失敗（Problem Details）"}
}


def create_app(tracer_provider: TracerProvider | None = None) -> FastAPI:
    tracer = (tracer_provider or telemetry.provider()).get_tracer(SERVICE_NAME)
    app = FastAPI(title=SERVICE_NAME, version=__version__, responses=PROBLEM_RESPONSES)

    @app.middleware("http")
    async def root_span(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        with tracer.start_as_current_span("http") as span:
            response = await call_next(request)
            route = request.scope.get("route")
            span.update_name(f"{request.method} {getattr(route, 'path', 'unknown')}")
            span.set_attribute("http.request.method", request.method)
            span.set_attribute("http.response.status_code", response.status_code)
            if response.status_code >= 500:
                span.set_status(Status(StatusCode.ERROR))
                span.set_attribute("error.type", str(response.status_code))
            return response

    @app.exception_handler(HTTPException)
    async def http_problem(_: Request, exc: HTTPException) -> JSONResponse:
        return problem(exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        return problem(422, "invalid_request", "送られた中身が正しくない", str(exc.errors())[:500])

    @app.get("/health", response_model=domain.Health)
    def health() -> domain.Health:
        return domain.health()

    return app
