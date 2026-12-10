"""本物の GitHub とのつなぎ（REST API）。HTTP は作り物（httpx.MockTransport）で受ける。"""

import json
from typing import Any

import httpx
import pytest

from application_creator.adapters.github import GitHub, GitHubError
from application_creator.core.errors import MergeRefusedError, RepoGoneError

SHA = "a" * 40


class FakeApi:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Any]] = []
        self.requests: list[httpx.Request] = []
        self.issues: list[dict[str, Any]] = []
        self.pulls: list[dict[str, Any]] = []
        self.workflow_runs: list[dict[str, Any]] = []
        self.jobs: dict[int, list[dict[str, Any]]] = {}
        self.pr_head = SHA

    def __call__(self, request: httpx.Request) -> httpx.Response:  # noqa: PLR0911, PLR0912 - 道ごとに返す作り物の API
        body: Any = json.loads(request.content) if request.content else None
        path = request.url.path
        self.calls.append((request.method, path, body))
        self.requests.append(request)
        assert request.headers["Authorization"] == "Bearer tok"
        if request.method == "GET" and path == "/repos/o/r/issues":
            return httpx.Response(200, json=self.issues)
        if request.method == "POST" and path == "/repos/o/r/issues":
            self.issues.append({"number": 7, "title": body["title"], "pull_request": None})
            return httpx.Response(201, json={"number": 7})
        if request.method == "POST" and path == "/repos/o/r/issues/7/labels":
            return httpx.Response(200, json=[{"name": n} for n in body["labels"]])
        if request.method == "POST" and path in ("/repos/o/r/issues/7/comments", "/repos/o/r/issues/8/comments"):
            return httpx.Response(201, json={})
        if request.method == "GET" and path == "/repos/o/r/pulls":
            return httpx.Response(200, json=self.pulls)
        if request.method == "POST" and path == "/repos/o/r/pulls":
            return httpx.Response(201, json={"number": 8})
        if request.method == "GET" and path == "/repos/o/r/pulls/8":
            return httpx.Response(200, json={"number": 8, "head": {"sha": self.pr_head}})
        if request.method == "GET" and path == "/repos/o/r/actions/runs":
            assert request.url.params["head_sha"] == SHA
            return httpx.Response(
                200, json={"total_count": len(self.workflow_runs), "workflow_runs": self.workflow_runs}
            )
        if request.method == "GET" and path.startswith("/repos/o/r/actions/runs/") and path.endswith("/jobs"):
            run_id = int(path.split("/")[-2])
            return httpx.Response(200, json={"jobs": self.jobs.get(run_id, [])})
        if request.method == "GET" and path == "/repos/o/r/commits/forbidden/check-runs":
            return httpx.Response(403, json={"message": "Resource not accessible by personal access token"})
        if request.method == "GET" and path == "/repos/o/r/actions/jobs/11/logs":
            return httpx.Response(200, text="FAILED tests/test_calc.py::test_mul - AssertionError\n")
        if request.method == "PATCH" and path == "/repos/o/r/pulls/8":
            return httpx.Response(200, json={"number": 8})
        if request.method == "PATCH" and path == "/repos/o/r/issues/7":
            return httpx.Response(200, json={"state": "closed"})
        if request.method == "PUT" and path == "/repos/o/r/pulls/8/merge":
            return httpx.Response(200, json={"merged": True})
        return httpx.Response(404, json={"message": f"想定していない {request.method} {path}"})


@pytest.fixture
def api() -> FakeApi:
    return FakeApi()


@pytest.fixture
def gh(api: FakeApi) -> GitHub:
    return GitHub("o", "r", "tok", transport=httpx.MockTransport(api))


def run(status: str, conclusion: str | None, name: str = "ci", run_id: int = 100) -> dict[str, Any]:
    return {"id": run_id, "name": name, "status": status, "conclusion": conclusion}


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


def test_ci_is_pending_until_every_workflow_run_completes(gh: GitHub, api: FakeApi) -> None:
    assert gh.ci_status(SHA) == ("missing", "")  # まだワークフローが 1 つも始まっていない
    api.workflow_runs = [run("completed", "success"), run("in_progress", None, "e2e", 101)]
    assert gh.ci_status(SHA) == ("pending", "")
    api.workflow_runs = [run("completed", "success"), run("completed", "skipped", "e2e", 101)]
    assert gh.ci_status(SHA) == ("success", "")


def test_ci_failure_brings_the_failed_job_log(gh: GitHub, api: FakeApi) -> None:
    api.workflow_runs = [run("completed", "failure", "ci", 100)]
    api.jobs[100] = [
        {"id": 11, "name": "test", "conclusion": "failure"},
        {"id": 12, "name": "lint", "conclusion": "success"},
    ]
    state, log = gh.ci_status(SHA)
    assert state == "failure"
    assert "test_mul" in log
    assert "「ci / test」" in log  # どのジョブが落ちたか


def test_api_errors_carry_the_reason(gh: GitHub) -> None:
    """403 などのとき、GitHub が返した理由を例外に入れる（記録から原因が分かるように）。"""
    with pytest.raises(GitHubError, match="Resource not accessible"):
        gh._get("/commits/forbidden/check-runs")


def test_merge_checks_ci_and_head_then_names_the_commit(gh: GitHub, api: FakeApi) -> None:
    api.workflow_runs = [run("completed", "success")]
    gh.merge(8, SHA)
    put = next(c for c in api.calls if c[0] == "PUT")
    assert put[2] == {"merge_method": "squash", "sha": SHA}


def test_merge_is_refused_when_ci_has_not_passed(gh: GitHub, api: FakeApi) -> None:
    api.workflow_runs = [run("completed", "failure")]
    with pytest.raises(MergeRefusedError, match="CI"):
        gh.merge(8, SHA)
    assert not [c for c in api.calls if c[0] == "PUT"]


def test_merge_is_refused_when_the_head_moved(gh: GitHub, api: FakeApi) -> None:
    api.workflow_runs = [run("completed", "success")]
    api.pr_head = "b" * 40
    with pytest.raises(MergeRefusedError, match="先端"):
        gh.merge(8, SHA)
    assert not [c for c in api.calls if c[0] == "PUT"]


def test_owner_and_repo_come_from_the_remote_url() -> None:
    assert GitHub.parse_remote("https://github.com/hrt-0522/Application-Creator.git") == (
        "hrt-0522",
        "Application-Creator",
    )
    assert GitHub.parse_remote("git@github.com:hrt-0522/Application-Creator.git") == ("hrt-0522", "Application-Creator")
    with pytest.raises(ValueError, match="GitHub"):
        GitHub.parse_remote("https://example.com/x/y.git")


def test_close_issue_comments_then_closes(gh: GitHub, api: FakeApi) -> None:
    gh.close_issue(7, "マージした")
    assert ("POST", "/repos/o/r/issues/7/comments", {"body": "マージした"}) in api.calls
    assert ("PATCH", "/repos/o/r/issues/7", {"state": "closed", "state_reason": "completed"}) in api.calls


def test_pr_base_can_be_moved_to_main(gh: GitHub, api: FakeApi) -> None:
    gh.set_pr_base(8, "main")
    assert ("PATCH", "/repos/o/r/pulls/8", {"base": "main"}) in api.calls


def test_signals_are_the_open_application_creator_issues_without_pull_requests(gh: GitHub, api: FakeApi) -> None:
    api.issues = [
        {
            "number": 3,
            "title": "E2E が main で落ちた",
            "body": "<!-- baton-run: 100 -->",
            "pull_request": None,
            "created_at": "2026-12-10T00:00:00Z",
        },
        {"number": 4, "title": "PR", "body": "", "pull_request": {"url": "x"}},
        {"number": 5, "title": "人が書いた", "body": None},
    ]
    # created_at は、仕分けまでの時間の SLO（docs/slo.md）に使う
    assert gh.signals() == [
        {
            "number": 3,
            "title": "E2E が main で落ちた",
            "body": "<!-- baton-run: 100 -->",
            "created_at": "2026-12-10T00:00:00Z",
        },
        {"number": 5, "title": "人が書いた", "body": "", "created_at": None},
    ]
    asked = [r.url.params["labels"] for r in api.requests if r.url.path == "/repos/o/r/issues"]
    assert asked == ["application-creator", "baton"]  # 新しい名前のラベルと、前の名前のラベルの両方を読む
    assert all(r.url.params["state"] == "open" for r in api.requests)


def test_run_log_brings_the_failed_jobs_of_one_workflow_run(gh: GitHub, api: FakeApi) -> None:
    api.jobs[100] = [
        {"id": 11, "name": "e2e", "conclusion": "failure"},
        {"id": 12, "name": "lint", "conclusion": "success"},
    ]
    log = gh.run_log(100)
    assert "test_mul" in log
    assert "e2e" in log


def test_a_label_can_be_added_to_an_issue(gh: GitHub, api: FakeApi) -> None:
    gh.add_label(7, "emulator-unsupported")
    assert ("POST", "/repos/o/r/issues/7/labels", {"labels": ["emulator-unsupported"]}) in api.calls


def test_dependabot_prs_are_the_open_prs_by_the_bot(gh: GitHub, api: FakeApi) -> None:
    api.pulls = [
        {
            "number": 21,
            "title": "Bump x",
            "user": {"login": "dependabot[bot]"},
            "head": {"ref": "dependabot/pip/x", "sha": SHA},
        },
        {"number": 22, "title": "feat", "user": {"login": "hrt"}, "head": {"ref": "feature/T1", "sha": SHA}},
    ]
    assert gh.dependabot_prs() == [{"number": 21, "title": "Bump x", "branch": "dependabot/pip/x", "sha": SHA}]


def test_close_pr_comments_then_closes(gh: GitHub, api: FakeApi) -> None:
    gh.close_pr(8, "K001 で取り込んだ")
    assert ("POST", "/repos/o/r/issues/8/comments", {"body": "K001 で取り込んだ"}) in api.calls
    assert ("PATCH", "/repos/o/r/pulls/8", {"state": "closed"}) in api.calls


def test_a_deleted_repository_is_told_apart_from_other_failures() -> None:
    """リポジトリが消えたら（404）、ランナーがそのプロダクトを止められるように、別の例外にする（11.5 節）。"""
    gone = GitHub(
        "o", "gone", "tok", transport=httpx.MockTransport(lambda r: httpx.Response(404, json={"message": "Not Found"}))
    )
    with pytest.raises(RepoGoneError, match="404"):
        gone.signals()
    broken = GitHub(
        "o", "r", "tok", transport=httpx.MockTransport(lambda r: httpx.Response(500, json={"message": "x"}))
    )
    with pytest.raises(GitHubError) as info:
        broken.signals()
    assert not isinstance(info.value, RepoGoneError)
    assert info.value.status == 500


def test_the_default_branch_of_an_adopted_repository_is_read() -> None:
    """取り込むリポジトリの既定のブランチ（M9、11.3 節）。読めなければ GitHubError（依頼を bad/ に移す）。"""

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/o/old":
            return httpx.Response(200, json={"default_branch": "master"})
        return httpx.Response(404, json={"message": "Not Found"})

    assert GitHub("o", "old", "tok", transport=httpx.MockTransport(answer)).default_branch() == "master"
    with pytest.raises(GitHubError, match="404"):
        GitHub("o", "nope", "tok", transport=httpx.MockTransport(answer)).default_branch()
