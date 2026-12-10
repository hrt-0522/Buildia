"""M9 の確かめの道具（tools/try_adopt.py）。本物の動きは Mac で確かめる。ここでは引数と、Issue の立て方だけ。"""

import json

import httpx
import pytest
import try_adopt

from application_creator.adapters.github import GitHub


def test_the_tool_needs_a_repository_a_title_and_a_body() -> None:
    with pytest.raises(SystemExit):
        try_adopt.main(["o/r"])


def test_an_issue_is_opened_with_the_label() -> None:
    sent: list[dict[str, object]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(201, json={"number": 12})

    gh = GitHub("o", "r", "tok", transport=httpx.MockTransport(answer))
    assert gh.open_issue("ボタンを直す", "押しても動かない", ["application-creator"]) == 12
    assert sent == [{"title": "ボタンを直す", "body": "押しても動かない", "labels": ["application-creator"]}]


def test_the_expected_kind_must_be_fix_or_feature() -> None:
    with pytest.raises(SystemExit):
        try_adopt.main(["o/r", "題", "本文", "bug"])


@pytest.mark.parametrize(
    ("row", "kind"),
    [
        ({"verdict": "new", "task_id": "K001"}, "fix"),
        ({"verdict": "feature", "task_id": "F001"}, "feature"),
        ({"verdict": "feature_done", "task_id": "F001"}, "feature"),
    ],
)
def test_the_kind_is_read_from_the_latest_row(row: dict[str, str], kind: str) -> None:
    assert try_adopt.kind_of(row) == kind


def test_a_feature_is_finished_only_when_all_its_tasks_are_done() -> None:
    """機能に回った Issue は、機能 F00x と、計画で展開した F00x-* がすべて終わるまで追う（#131）。"""
    tasks = [
        {"task_id": "K001", "status": "done"},
        {"task_id": "F001", "status": "done"},
        {"task_id": "F001-T01", "status": "running"},
        {"task_id": "F0010", "status": "running"},
    ]
    assert try_adopt.feature_state(tasks, "F001") is None
    tasks[2]["status"] = "done"
    assert try_adopt.feature_state(tasks, "F001") == "done"
    tasks[2]["status"] = "waiting_human"
    assert try_adopt.feature_state(tasks, "F001") == "waiting_human"
    assert try_adopt.feature_state([{"task_id": "K001", "status": "done"}], "F001") is None


def test_a_different_kind_than_expected_fails_the_check() -> None:
    assert try_adopt.kind_checks("feature", "fix") == {"仕分けが期待どおり（feature）": False}
    assert try_adopt.kind_checks("fix", "fix") == {"仕分けが期待どおり（fix）": True}
    assert try_adopt.kind_checks(None, "fix") == {}
