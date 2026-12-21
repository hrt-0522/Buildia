"""1台を回す4人用の試行。親だけが時間枠と資格を持つ（ADR 0075）。"""

import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from hashlib import sha256
from threading import Lock
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from buildia import islands
from buildia.pirate_puzzle import Identifier, One

_PATH = "/api/v1/portal/islands"
Bearer = Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]

_PHRASE = re.compile(
    r"(?P<players>(?:4人|よにん)(?:用|みんな)?)"
    r"|(?P<device>(?:(?:スマホ|スマートフォン|端末|携帯)(?:は|を)?)?1台(?:だけ|を?回して|を?使って|を?共有して)?)"
    r"|(?P<time>(?:あと|残り)?5分(?:以内|間)?)"
    r"|(?P<sound>無音|音なし|音無し|音の出ない|音を出さない|音が出ない|音を出さずに?|声を出さずに?|声を出さない|静かに|しゃべらずに?)"
    r"|(?P<together>みんなで|協力して|協力型|一緒に|順番に)"
    r"|(?P<puzzle>(?:謎|なぞ)(?:解き|とき)(?:ゲーム)?|謎を解きたい|謎を解く|5つの島と宝の地図)"
    r"|(?P<play>遊べる|遊びたい|できる|やりたい|したい|楽しめる)"
    r"|(?P<request>作って(?:ください|ほしい)?|お願いします|お願い|ください)"
)


def validate_prompt(prompt: str) -> None:
    text = re.sub(r"[ \t\r\n　]", "", prompt.translate(str.maketrans("１４５一四五", "145145"))).strip("、。,，！!")
    seen: set[str] = set()
    while text:
        match = _PHRASE.match(text)
        if not match or not match.lastgroup or match.lastgroup in seen:
            raise HTTPException(422, "4人でスマホ1台を回す無音の謎解きに対応しています。条件を確認してください。")
        seen.add(match.lastgroup)
        text = text[match.end() :]
        if text.startswith(("で", "の", "を", "が")) and not text.startswith("できる"):
            text = text[1:]
        text = text.lstrip("、。,，！!")
    if not {"players", "puzzle"} <= seen:
        raise HTTPException(422, "人数と遊びの種類を確認してください。")


class _Input(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    version: One


class Budget(_Input):
    retry: str = Field(pattern=r"^[0-9a-f]{64}$", repr=False)
    remainingMs: int = Field(gt=0, le=300000)


class Ticket(BaseModel):
    attempt: Identifier
    token: str = Field(repr=False)
    remainingMs: int


class Edit(_Input):
    revision: int = Field(ge=0)
    prompt: str = Field(min_length=1, max_length=200, repr=False)


class Action(_Input):
    revision: int = Field(ge=1)
    operation: Identifier
    turn: int = Field(ge=1, le=5)
    choice: Identifier


class Snapshot(BaseModel):
    revision: int
    remainingMs: int
    view: islands.Finished | islands.View | None


@dataclass
class _Session:
    token: str = field(repr=False)
    budget: Budget = field(repr=False)
    deadline: float
    edit: Edit | None = None
    game: islands.Game | None = None
    accepted: dict[str, Action] = field(default_factory=dict)

    @property
    def revision(self) -> int:
        return self.edit.revision + 1 + len(self.accepted) if self.edit else 0

    def snapshot(self, now: float) -> Snapshot:
        if now >= self.deadline:
            raise _expired()
        return Snapshot(
            revision=self.revision,
            remainingMs=int((self.deadline - now) * 1000),
            view=self.game.view() if self.game else None,
        )


def _expired() -> HTTPException:
    return HTTPException(401, "試行を確認できません。", headers={"WWW-Authenticate": "Bearer"})


def _conflict() -> HTTPException:
    return HTTPException(409, "現在の進み具合を確認してください。")


def _prepare() -> islands.Game:
    try:
        plan = islands.MapPlan.model_validate(islands.generate())
        if islands.check(plan) is not True:
            raise ValueError
        return islands.Game(plan)
    except Exception:
        raise HTTPException(503, "問題を検査できませんでした。") from None


@dataclass
class _Registry:
    capacity: int
    active: dict[str, _Session] = field(default_factory=dict)
    retired: dict[bytes, float] = field(default_factory=dict)

    def retire(self, key: str) -> None:
        current = self.active.pop(key)
        # 古い送信が遅れて届いても新しい枠を発行しない。資格と作品は捨てる。
        self.retired[sha256(current.budget.retry.encode()).digest()] = current.deadline + 300

    def reserve(self, budget: Budget, start: float, now: float) -> Ticket:
        deadline = start + budget.remainingMs / 1000
        for key, current in list(self.active.items()):
            if current.deadline <= now:
                self.retire(key)
            elif secrets.compare_digest(current.budget.retry, budget.retry):
                if current.budget != budget:
                    raise _conflict()
                return Ticket(attempt=key, token=current.token, remainingMs=current.snapshot(now).remainingMs)
        self.retired = {k: v for k, v in self.retired.items() if v > now}
        if sha256(budget.retry.encode()).digest() in self.retired:
            raise _conflict()
        attempt = secrets.token_urlsafe(18)
        if len(self.active) >= self.capacity or len(self.retired) >= 4096 or attempt in self.active or now >= deadline:
            raise HTTPException(503, "試行を開始できませんでした。")
        current = _Session(secrets.token_urlsafe(32), budget, deadline)
        self.active[attempt] = current
        return Ticket(attempt=attempt, token=current.token, remainingMs=current.snapshot(now).remainingMs)


def register(portal: FastAPI, capacity: int, clock: Callable[[], float], error: type[BaseModel]) -> None:
    registry = _Registry(capacity)
    lock = Lock()
    item = _PATH + "/{attempt}"

    def authorize(attempt: str, auth: HTTPAuthorizationCredentials) -> _Session:
        current = registry.active.get(attempt)
        if (
            current is None
            or current.deadline <= clock()
            or not auth.credentials.isascii()
            or not secrets.compare_digest(current.token, auth.credentials)
        ):
            raise _expired()
        return current

    @portal.post(_PATH, responses={409: {"model": error}, 503: {"model": error}})
    def reserve(budget: Budget) -> Ticket:
        start = clock()
        with lock:
            return registry.reserve(budget, start, clock())

    @portal.get(item, responses={401: {"model": error}})
    def read(attempt: Identifier, auth: Bearer) -> Snapshot:
        with lock:
            return authorize(attempt, auth).snapshot(clock())

    def editable(attempt: str, order: Edit, auth: HTTPAuthorizationCredentials) -> _Session:
        current = authorize(attempt, auth)
        if current.edit != order and (current.accepted or order.revision != current.revision):
            raise _conflict()
        return current

    @portal.put(item, responses={401: {"model": error}, 409: {"model": error}, 503: {"model": error}})
    def edit(attempt: Identifier, order: Edit, auth: Bearer) -> Snapshot:
        with lock:
            current = editable(attempt, order, auth)
            if current.edit == order:
                return current.snapshot(clock())
        # 検査中も閉じられる。確定直前に資格・期限・編集競合をもう一度調べる。
        validate_prompt(order.prompt)
        game = _prepare()
        with lock:
            current = editable(attempt, order, auth)
            now = clock()
            if now >= current.deadline:
                raise _expired()
            if current.edit == order:
                return current.snapshot(now)
            current.edit = order
            current.game = game
            return current.snapshot(now)

    @portal.post(item + "/moves", responses={401: {"model": error}, 409: {"model": error}})
    def move(attempt: Identifier, action: Action, auth: Bearer) -> Snapshot:
        with lock:
            current = authorize(attempt, auth)
            prior = current.accepted.get(action.operation)
            if prior == action:
                return current.snapshot(clock())
            if prior or action.revision != current.revision or current.game is None:
                raise _conflict()
            try:
                game = current.game.play(action.turn, action.choice)
            except ValueError:
                raise _conflict() from None
            now = clock()
            if now >= current.deadline:
                raise _expired()
            current.game = game
            current.accepted[action.operation] = action
            return current.snapshot(now)

    @portal.delete(item, status_code=204, responses={401: {"model": error}})
    def close(attempt: Identifier, auth: Bearer) -> Response:
        with lock:
            authorize(attempt, auth)
            registry.retire(attempt)
        return Response(status_code=204)
