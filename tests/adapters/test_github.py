"""本物の GitHub とのつなぎ（REST API）。HTTP は作り物（httpx.MockTransport）で受ける。"""

import json
from typing import Any

import httpx
import pytest

from baton.adapters.github import GitHub, MergeRefusedError

SHA = "a" * 40


class FakeApi:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Any]] = []
        self.issues: list[dict[str, Any]] = []
        self.pulls: list[dict[str, Any]] = []
        self.check_runs: list[dict[str, Any]] = []
        self.pr_head = SHA

    def __call__(self, request: httpx.Request) -> httpx.Response:  # noqa: PLR0911 - 道ごとに返す作り物の API
        body: Any = json.loads(request.content) if request.content else None
        path = request.url.path
        self.calls.append((request.method, path, body))
        assert request.headers["Authorization"] == "Bearer tok"
        if request.method == "GET" and path == "/repos/o/r/issues":
            return httpx.Response(200, json=self.issues)
        if request.method == "POST" and path == "/repos/o/r/issues":
            self.issues.append({"number": 7, "title": body["title"], "pull_request": None})
            return httpx.Response(201, json={"number": 7})
        if request.method == "POST" and path == "/repos/o/r/issues/7/comments":
            return httpx.Response(201, json={})
        if request.method == "GET" and path == "/repos/o/r/pulls":
            return httpx.Response(200, json=self.pulls)
        if request.method == "POST" and path == "/repos/o/r/pulls":
            return httpx.Response(201, json={"number": 8})
        if request.method == "GET" and path == "/repos/o/r/pulls/8":
            return httpx.Response(200, json={"number": 8, "head": {"sha": self.pr_head}})
        if request.method == "GET" and path == f"/repos/o/r/commits/{SHA}/check-runs":
            return httpx.Response(200, json={"total_count": len(self.check_runs), "check_runs": self.check_runs})
        if request.method == "GET" and path == "/repos/o/r/actions/jobs/11/logs":
            return httpx.Response(200, text="FAILED tests/test_calc.py::test_mul - AssertionError\n")
        if request.method == "PUT" and path == "/repos/o/r/pulls/8/merge":
            return httpx.Response(200, json={"merged": True})
        return httpx.Response(404, json={"message": f"想定していない {request.method} {path}"})


@pytest.fixture
def api() -> FakeApi:
    return FakeApi()


@pytest.fixture
def gh(api: FakeApi) -> GitHub:
    return GitHub("o", "r", "tok", transport=httpx.MockTransport(api))


def run(status: str, conclusion: str | None, name: str = "check", run_id: int = 11) -> dict[str, Any]:
    return {"id": run_id, "name": name, "status": status, "conclusion": conclusion, "app": {"slug": "github-actions"}}


def test_issue_is_created_once_with_the_label(gh: GitHub, api: FakeApi) -> None:
    assert gh.ensure_issue("T1 足し算", "本文") == 7
    created = [c for c in api.calls if c[0] == "POST" and c[1] == "/repos/o/r/issues"]
    assert created[0][2]["labels"] == ["baton-task"]
    assert gh.ensure_issue("T1 足し算", "本文") == 7
    assert len([c for c in api.calls if c[0] == "POST"]) == 1


def test_pr_is_reused_when_open(gh: GitHub, api: FakeApi) -> None:
    assert gh.ensure_pr("feature/T1", "feat: T1", "Closes #7") == 8
    body = next(c[2] for c in api.calls if c[0] == "POST" and c[1] == "/repos/o/r/pulls")
    assert body == {"title": "feat: T1", "head": "feature/T1", "base": "main", "body": "Closes #7"}
    api.pulls = [{"number": 8, "head": {"ref": "feature/T1"}}]
    assert gh.ensure_pr("feature/T1", "feat: T1", "Closes #7") == 8


def test_ci_is_pending_until_every_check_completes(gh: GitHub, api: FakeApi) -> None:
    assert gh.ci_status(SHA) == ("pending", "")  # まだチェックが 1 つも無い
    api.check_runs = [run("completed", "success"), run("in_progress", None, "e2e", 12)]
    assert gh.ci_status(SHA) == ("pending", "")
    api.check_runs = [run("completed", "success"), run("completed", "skipped", "e2e", 12)]
    assert gh.ci_status(SHA) == ("success", "")


def test_ci_failure_brings_the_failed_job_log(gh: GitHub, api: FakeApi) -> None:
    api.check_runs = [run("completed", "failure", "test")]
    state, log = gh.ci_status(SHA)
    assert state == "failure"
    assert "test_mul" in log
    assert "test" in log  # どのチェックが落ちたか


def test_merge_checks_ci_and_head_then_names_the_commit(gh: GitHub, api: FakeApi) -> None:
    api.check_runs = [run("completed", "success")]
    gh.merge(8, SHA)
    put = next(c for c in api.calls if c[0] == "PUT")
    assert put[2] == {"merge_method": "squash", "sha": SHA}


def test_merge_is_refused_when_ci_has_not_passed(gh: GitHub, api: FakeApi) -> None:
    api.check_runs = [run("completed", "failure")]
    with pytest.raises(MergeRefusedError, match="CI"):
        gh.merge(8, SHA)
    assert not [c for c in api.calls if c[0] == "PUT"]


def test_merge_is_refused_when_the_head_moved(gh: GitHub, api: FakeApi) -> None:
    api.check_runs = [run("completed", "success")]
    api.pr_head = "b" * 40
    with pytest.raises(MergeRefusedError, match="先端"):
        gh.merge(8, SHA)
    assert not [c for c in api.calls if c[0] == "PUT"]


def test_owner_and_repo_come_from_the_remote_url() -> None:
    assert GitHub.parse_remote("https://github.com/hrt-0522/baton.git") == ("hrt-0522", "baton")
    assert GitHub.parse_remote("git@github.com:hrt-0522/baton.git") == ("hrt-0522", "baton")
    with pytest.raises(ValueError, match="GitHub"):
        GitHub.parse_remote("https://example.com/x/y.git")
