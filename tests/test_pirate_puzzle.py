"""海賊の1問。配布契約とサーバーの判定を別々に確かめる。"""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from buildia.pirate_puzzle import Puzzle, generate, start

STAR = "海賊の宝は星の印の箱にある。どちらかな？"
MOON = "海賊の宝は月の印の箱にある。どちらかな？"
EXAMPLE = {
    "version": 1,
    "attempt": "a7",
    "component": "chestChoice",
    "clue": STAR,
    "choices": [{"id": "left", "icon": "moon"}, {"id": "right", "icon": "star"}],
}
REQUEST: dict[str, Any] = dict(attempt="a7", players=1, theme="pirate", questions=1, left="moon", target="star")
MOVE: dict[str, Any] = dict(attempt="a7", operation="op1", turn=1, choice="right")
ICONS = frozenset({"moon", "star"})


@pytest.mark.parametrize(
    ("left", "target", "clue", "answer"),
    [
        ("moon", "star", STAR, "right"),
        ("star", "star", STAR, "left"),
        ("moon", "moon", MOON, "left"),
        ("star", "moon", MOON, "right"),
    ],
)
def test_generate(left: str, target: str, clue: str, answer: str) -> None:
    request = {**REQUEST, "left": left, "target": target}
    puzzle = generate(**request)
    assert puzzle == generate(**request)
    other = "star" if left == "moon" else "moon"
    assert json.loads(puzzle.model_dump_json()) == {
        **EXAMPLE,
        "clue": clue,
        "choices": [{"id": "left", "icon": left}, {"id": "right", "icon": other}],
    }
    assert start(puzzle, icons=ICONS).answer == answer


@pytest.mark.parametrize(
    "bad",
    [
        {"players": 2},
        {"players": True},
        {"players": 1.0},
        {"questions": 0},
        {"questions": True},
        {"theme": "space"},
        {"target": "sun"},
        {"left": "sun"},
        {"attempt": "../x"},
    ],
)
def test_request(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        generate(**{**REQUEST, **bad})


@pytest.mark.parametrize(
    "bad",
    [
        {"version": 2},
        {"version": True},
        {"version": 1.0},
        {"version": "1"},
        {"attempt": ""},
        {"attempt": "a7\n"},
        {"attempt": "x" * 65},
        {"component": "script"},
        {"clue": "<script>"},
        {"code": "alert(1)"},
        {"answer": "right"},
        {"choices": []},
        {"choices": [{"id": "right", "icon": "moon"}, {"id": "left", "icon": "star"}]},
    ],
)
def test_reject_payload(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Puzzle.model_validate_json(json.dumps({**EXAMPLE, **bad}))


@pytest.mark.parametrize(
    "bad",
    [
        {"id": "left"},
        {"id": "other"},
        {"icon": "moon"},
        {"icon": "https://example.org"},
        {"icon": None},
        {"code": "run()"},
    ],
)
def test_reject_choice(bad: dict[str, Any]) -> None:
    data = json.loads(json.dumps(EXAMPLE))
    data["choices"][1].update(bad)
    with pytest.raises(ValidationError):
        Puzzle.model_validate(data)


def test_two_matches_and_missing_mark() -> None:
    data = json.loads(json.dumps(EXAMPLE))
    data["choices"][0]["icon"] = "star"
    with pytest.raises(ValidationError):
        Puzzle.model_validate(data)
    del data["choices"][0]["icon"]
    with pytest.raises(ValidationError):
        Puzzle.model_validate(data)


@pytest.mark.parametrize("icons", [set(), {"moon"}, {"star"}])
def test_required_assets(icons: set[str]) -> None:
    with pytest.raises(ValueError, match="印"):
        start(Puzzle.model_validate(EXAMPLE), icons=icons)


@pytest.mark.parametrize(("choice", "correct"), [("left", False), ("right", True)])
def test_play_once(choice: str, correct: bool) -> None:
    state = start(Puzzle.model_validate(EXAMPLE), icons=ICONS)
    assert not state.finished
    assert state.score == 0
    assert state.correct is None
    move = {**MOVE, "choice": choice}
    result = state.select(**move)
    assert result == state.select(**move)
    assert result.finished
    assert result.correct is correct
    assert result.score == int(correct)
    assert result.select(**move) == result
    for change in ({"operation": "op2"}, {"choice": "left" if correct else "right"}, {"attempt": "old"}):
        with pytest.raises(ValueError, match=r"試行|手番|validation error"):
            result.select(**{**move, **change})
    assert not state.finished


@pytest.mark.parametrize(
    "bad",
    [
        {"attempt": "old"},
        {"turn": 2},
        {"turn": True},
        {"turn": 1.0},
        {"choice": "middle"},
        {"operation": ""},
        {"operation": "../x"},
        {"expired": True},
    ],
)
def test_invalid_move(bad: dict[str, Any]) -> None:
    state = start(generate(**REQUEST), icons=ICONS)
    with pytest.raises(ValueError, match=r"試行|手番|validation error"):
        state.select(**{**MOVE, **bad})
    assert state.score == 0
    assert not state.finished


def test_recheck_before_start() -> None:
    puzzle = Puzzle.model_validate(EXAMPLE)
    with pytest.raises(ValidationError):
        start(puzzle.model_copy(update={"version": True}), icons=ICONS)
    with pytest.raises(ValueError, match="印"):
        start(puzzle, icons="moonstar")  # type: ignore[arg-type]
