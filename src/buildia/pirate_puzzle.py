"""共通ポータルの海賊の1問。端末に渡すのは Puzzle だけ。"""

from collections.abc import Set
from dataclasses import dataclass, field
from typing import Annotated, Literal, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictBool, model_validator, validate_call


def _integer(value: object) -> int:
    # Literal[1] だけでは True や 1.0 と区別できない。
    if type(value) is not int:
        raise ValueError("整数が必要です")
    return value


One = Annotated[Literal[1], BeforeValidator(_integer)]
Identifier = Annotated[str, Field(strict=True, pattern=r"^[A-Za-z0-9_-]{1,64}$")]
Icon = Literal["moon", "star"]
Side = Literal["left", "right"]
Clue = Literal["海賊の宝は月の印の箱にある。どちらかな？", "海賊の宝は星の印の箱にある。どちらかな？"]
_CLUES: dict[Icon, Clue] = {
    "moon": "海賊の宝は月の印の箱にある。どちらかな？",
    "star": "海賊の宝は星の印の箱にある。どちらかな？",
}


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, revalidate_instances="always")


class Left(_Record):
    id: Literal["left"]
    icon: Icon


class Right(_Record):
    id: Literal["right"]
    icon: Icon


class Puzzle(_Record):
    version: One
    attempt: Identifier
    component: Literal["chestChoice"]
    clue: Clue
    choices: tuple[Left, Right]

    @model_validator(mode="after")
    def unique_answer(self) -> Self:
        if sum(_CLUES[box.icon] == self.clue for box in self.choices) != 1:
            raise ValueError("手掛かりに合う箱が一つ必要です")
        return self


@validate_call
def generate(
    *, attempt: Identifier, players: One, theme: Literal["pirate"], questions: One, left: Icon, target: Icon
) -> Puzzle:
    """呼び出し側が左の印と探す印を独立に選ぶ。"""
    return Puzzle(
        version=1,
        attempt=attempt,
        component="chestChoice",
        clue=_CLUES[target],
        choices=(Left(id="left", icon=left), Right(id="right", icon="star" if left == "moon" else "moon")),
    )


@dataclass(frozen=True)
class State:
    """サーバー専用。確定した操作から結果を導き、得点の累積を避ける。"""

    attempt: str
    answer: Side
    players: Literal[1] = field(default=1, init=False)
    turn: Literal[1] = field(default=1, init=False)
    _move: tuple[str, Side] | None = None

    @property
    def finished(self) -> bool:
        return self._move is not None

    @property
    def correct(self) -> bool | None:
        return None if self._move is None else self._move[1] == self.answer

    @property
    def score(self) -> int:
        return int(self.correct is True)

    @validate_call
    def select(
        self, *, attempt: Identifier, operation: Identifier, turn: One, choice: Side, expired: StrictBool = False
    ) -> Self:
        if attempt != self.attempt or turn != self.turn or expired:
            raise ValueError("試行、手番、期限を確認してください")
        move = (operation, choice)
        if self._move == move:
            return self
        if self.finished:
            raise ValueError("終了した試行です")
        return type(self)(self.attempt, self.answer, _move=move)


def start(puzzle: Puzzle, *, icons: Set[str]) -> State:
    """検査済みの素材一覧と照合し、配布前に正解を固定する。"""
    puzzle = Puzzle.model_validate(puzzle)
    if not isinstance(icons, Set) or any(box.icon not in icons for box in puzzle.choices):
        raise ValueError("必要な印がありません")
    answer = next(box.id for box in puzzle.choices if _CLUES[box.icon] == puzzle.clue)
    return State(puzzle.attempt, answer)
