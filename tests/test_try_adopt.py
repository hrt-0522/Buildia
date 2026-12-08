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
