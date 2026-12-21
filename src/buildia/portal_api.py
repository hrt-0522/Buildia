"""利用者のパズルを試す独立の ASGI アプリ（ADR 0071）。"""

import json
import re
import secrets
import time
from collections.abc import AsyncGenerator, Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from threading import Lock
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from buildia import island_api, pirate_puzzle
from buildia.pirate_puzzle import Icon, Identifier, Puzzle, Side, State
from buildia.puzzle_composer import ICONS, Conditions, LocalComposer, Mode, Plan, compose

_PATH = "/api/v1/portal/puzzles"
Bearer = Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]
_UNCHECKED = "問題を検査できませんでした。"
_INVALID = "1人用の安全なパズルを1問、条件を確認して依頼してください。"


class Order(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=1, max_length=200)


class Issued(BaseModel):
    problem: Puzzle
    mode: Mode
    token: str = Field(repr=False)


class Move(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Identifier
    choice: Side


class Result(Move):
    attempt: Identifier
    correct: bool


class Error(BaseModel):
    detail: str


# 先頭から順に、条件ごとに一度だけ読む。未解釈の文字は残さない。
_PHRASE = re.compile(
    r"(?P<players>(?:1人|ひとり)(?:用)?|ソロ)"
    r"|(?P<device>(?:(?:スマホ|端末)は?)?1台)"
    r"|(?P<time>(?:あと|残り)?5分(?:以内|間)?)"
    r"|(?P<sound>無音|音なし|音無し|音の出ない|音を出さない|音が出ない|音を出さずに|声を出さずに)"
    r"|(?P<pair>(?:(?:宝箱|箱)を)?(?:左右に|横に)?並べて(?:タップ)?|見比べたい)"
    r"|(?P<flip>(?:(?:カード|札)を)?(?:1枚ずつ)?めくって(?:決定|決めたい)?|大きく見たい)"
    r"|(?P<target>[月星]の(?:印の)?(?:宝箱|箱)を探(?:したい|す))"
    r"|(?P<quick>サクッと)"
    r"|(?P<theme>海賊の宝探し|海賊|宝探し)"
    r"|(?P<puzzle>パズル)"
    r"|(?P<count>1問(?:だけ)?)"
    r"|(?P<play>遊べる|遊びたい)"
    r"|(?P<request>作って(?:ください|ほしい)?|お願いします|お願い|ください)"
)
_DIGITS = str.maketrans("１５一五", "1515")


def _mode(prompt: str) -> Conditions:
    text = re.sub(r"[ \t\r\n　]", "", prompt.translate(_DIGITS)).strip("、。,，！!")
    seen: set[str] = set()
    target: Icon | None = None
    treasure = False
    while text:
        match = _PHRASE.match(text)
        if not match or not match.lastgroup or match.lastgroup in seen:
            raise HTTPException(422, _INVALID)
        if match.lastgroup == "target":
            target = "moon" if text.startswith("月") else "star"
        if match.lastgroup == "theme":
            treasure = match.group().endswith("宝探し")
        seen.add(match.lastgroup)
        text = text[match.end() :]
        if text.startswith(("で", "の", "を")):
            text = text[1:]
        text = text.lstrip("、。,，！!")
    if ("puzzle" not in seen and not treasure and target is None) or {"pair", "flip"} <= seen:
        raise HTTPException(422, _INVALID)
    mode: Mode | None = "flip" if "flip" in seen else "pair" if "pair" in seen else None
    return Conditions(target, mode, "quick" in seen, "time" in seen)


def _unique(items: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(items)
    if len(fields) != len(items):
        raise HTTPException(422, "項目が重複しています。")
    return fields


class _Request(Request):
    async def stream(self) -> AsyncGenerator[bytes]:
        size = 0
        async for chunk in super().stream():
            size += len(chunk)
            if size > 8192:
                raise HTTPException(422, "本文が長すぎます。")
            yield chunk

    async def json(self) -> object:
        # 標準のデコーダーが同名の項目を上書きする前に検査する。
        try:
            return json.loads(await self.body(), object_pairs_hook=_unique)
        except (ValueError, RecursionError):
            raise HTTPException(422, "JSON の形式を確認してください。") from None


class _Route(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()

        async def checked(request: Request) -> Response:
            if len(request.headers.getlist("authorization")) > 1:
                raise HTTPException(401, "認証情報が重複しています。", headers={"WWW-Authenticate": "Bearer"})
            return await handle(_Request(request.scope, request.receive))

        return checked


@dataclass
class _Attempt:
    state: State
    token: str = field(repr=False)
    deadline: float


def _prepare(attempt: str, plan: Plan) -> tuple[Issued, State]:
    problem = pirate_puzzle.generate(
        attempt=attempt,
        players=1,
        theme="pirate",
        questions=1,
        left=plan.left,
        target=plan.target,
    )
    state = pirate_puzzle.start(problem, icons=frozenset(ICONS))
    expected: Side = "left" if plan.left == plan.target else "right"
    if problem.choices[0].icon != plan.left or state.answer != expected:
        raise ValueError("構成と問題が一致しません")
    result = Issued(problem=problem, mode=plan.mode, token=secrets.token_urlsafe(32))
    return result, state


def create_app(*, capacity: int = 256, clock: Callable[[], float] = time.monotonic) -> FastAPI:
    portal = FastAPI(
        title="Buildia Portal", openapi_url=None, redirect_slashes=False, responses={422: {"model": Error}}
    )
    portal.router.route_class = _Route
    attempts: dict[str, _Attempt] = {}
    lock = Lock()
    composer = LocalComposer.configured()

    @portal.middleware("http")
    async def no_store(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @portal.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": "入力の形式を確認してください。"}, status_code=422)

    def check_capacity(now: float) -> None:
        for key in list(attempts):
            if attempts[key].deadline <= now:
                del attempts[key]
        if len(attempts) >= capacity:
            raise HTTPException(503, "混雑しています。時間を置いてください。")

    @portal.post(_PATH, responses={503: {"model": Error}})
    async def issue(order: Order) -> Issued:
        deadline = clock() + 300
        try:
            conditions = _mode(order.prompt)
            with lock:
                check_capacity(clock())
            plan = await compose(conditions, composer)
            attempt = secrets.token_urlsafe(18)
            result, state = _prepare(attempt, plan)
        except (ValueError, RuntimeError, TypeError):
            raise HTTPException(503, _UNCHECKED) from None
        with lock:
            now = clock()
            check_capacity(now)
            if state.attempt != attempt or attempt in attempts or now >= deadline:
                raise HTTPException(503, "試行を開始できませんでした。")
            attempts[attempt] = _Attempt(state, result.token, deadline)
            return result

    def authorize(attempt: str, auth: HTTPAuthorizationCredentials) -> _Attempt:
        current = attempts.get(attempt)
        if (
            current is None
            or current.deadline <= clock()
            or not auth.credentials.isascii()
            or not secrets.compare_digest(current.token, auth.credentials)
        ):
            raise HTTPException(401, "試行を確認できません。", headers={"WWW-Authenticate": "Bearer"})
        return current

    @portal.post(_PATH + "/{attempt}/answer", responses={401: {"model": Error}, 409: {"model": Error}})
    def answer(attempt: Identifier, move: Move, auth: Bearer) -> Result:
        with lock:
            current = authorize(attempt, auth)
            try:
                current.state = current.state.select(
                    attempt=attempt, turn=1, operation=move.operation, choice=move.choice
                )
            except ValueError:
                raise HTTPException(409, "回答は確定しています。") from None
            correct = current.state.correct
            assert correct is not None
            return Result(attempt=attempt, operation=move.operation, choice=move.choice, correct=correct)

    @portal.delete(_PATH + "/{attempt}", status_code=204, responses={401: {"model": Error}})
    def close(attempt: Identifier, auth: Bearer) -> Response:
        with lock:
            authorize(attempt, auth)
            del attempts[attempt]
        return Response(status_code=204)

    island_api.register(portal, capacity, clock, Error)
    return portal


app = create_app()
