"""5つの島と宝の地図。生成と全経路検査はサーバー内で行う。"""

from dataclasses import dataclass, replace
from itertools import product
from secrets import SystemRandom
from typing import Literal, Self, get_args

from pydantic import BaseModel, ConfigDict

from buildia.pirate_puzzle import One

Animal = Literal["cat", "dog", "fox", "bear", "rabbit"]
Plant = Literal["rose", "pine", "palm", "cactus", "sunflower"]
Kind = Literal["animal", "plant"]
IDS = ("A", "B", "C", "D", "E")
SEARCH = ("animal", "plant")


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, revalidate_instances="always")


class Island(_Record):
    id: str
    animal: Animal
    plant: Plant


class MapPlan(_Record):
    version: One
    islands: tuple[Island, ...]
    order: tuple[str, ...]
    treasure: str


def generate() -> MapPlan:
    rng = SystemRandom()
    animals = rng.sample(get_args(Animal), 5)
    plants = rng.sample(get_args(Plant), 5)
    order = rng.sample(IDS, 5)
    board = tuple(Island(id=i, animal=a, plant=p) for i, a, p in zip(IDS, animals, plants, strict=True))
    return MapPlan(version=1, islands=board, order=tuple(order[:4]), treasure=order[-1])


class Clue(_Record):
    kind: Kind
    mark: Animal | Plant


def investigate(island: Island, choice: str) -> Clue:
    if choice == "animal":
        return Clue(kind="animal", mark=island.animal)
    if choice == "plant":
        return Clue(kind="plant", mark=island.plant)
    raise ValueError("調べ方が違います")


def remaining(board: tuple[Island, ...], clues: tuple[Clue, ...]) -> set[str]:
    return {i.id for i in board if all(investigate(i, c.kind).mark != c.mark for c in clues)}


class View(_Record):
    version: One = 1
    islands: tuple[Island, ...]
    turn: int
    choices: tuple[str, ...]
    clues: tuple[Clue, ...]


class Finished(View):
    correct: bool


@dataclass(frozen=True)
class Game:
    plan: MapPlan
    clues: tuple[Clue, ...] = ()
    correct: bool | None = None

    @property
    def turn(self) -> int:
        return len(self.clues) + 1

    def view(self) -> View | Finished:
        if self.correct is not None:
            return Finished(
                islands=self.plan.islands, turn=self.turn, choices=(), clues=self.clues, correct=self.correct
            )
        choices = SEARCH if self.turn <= 4 else IDS
        return View(islands=self.plan.islands, turn=self.turn, choices=choices, clues=self.clues)

    def play(self, turn: int, choice: str) -> Self:
        if type(turn) is not int or turn != self.turn or self.correct is not None:
            raise ValueError("手番が違います")
        if turn == 5:
            return replace(self, correct=judge(self.plan, self.clues, choice))
        target = self.plan.order[turn - 1]
        island = next(i for i in self.plan.islands if i.id == target)
        return replace(self, clues=(*self.clues, investigate(island, choice)))


def judge(plan: MapPlan, clues: tuple[Clue, ...], choice: str) -> bool:
    if len(clues) != 4 or choice not in IDS or remaining(plan.islands, clues) != {plan.treasure}:
        raise ValueError("全員の回答を確認できません")
    return choice == plan.treasure


def check(candidate: MapPlan) -> bool:
    plan = MapPlan.model_validate(candidate)
    if (
        tuple(i.id for i in plan.islands) != IDS
        or {i.animal for i in plan.islands} != set(get_args(Animal))
        or {i.plant for i in plan.islands} != set(get_args(Plant))
        or sorted((*plan.order, plan.treasure)) != list(IDS)
    ):
        raise ValueError("島と印がそろっていません")
    for route in product(SEARCH, repeat=4):
        game = Game(plan)
        for turn, choice in enumerate(route, 1):
            game = game.play(turn, choice)
            possible = remaining(plan.islands, game.clues)
            if len(possible) != 5 - turn or plan.treasure not in possible:
                raise ValueError("候補の数が違います")
        if game.play(5, plan.treasure).correct is not True:
            raise ValueError("宝の位置が違います")
    return True
