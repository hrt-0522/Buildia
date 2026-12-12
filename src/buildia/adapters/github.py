"""本物の GitHub とのつなぎ（REST API と git）。ランナーだけが使う。PAT はエージェントのコンテナに渡さない。

マージの関門はランナーが持つ（基本設計書 10.2 節。GitHub Free のプライベートリポジトリではブランチ保護が使えない）：
PR の先端がそのコミットで、そのコミットの CI のチェックがすべて成功したことを確かめてから、
そのコミットを指定してマージする。
"""

import base64
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Literal

import httpx

from buildia.core.errors import MergeRefusedError, RepoGoneError
from buildia.core.fingerprint import strip_line_stamps
from buildia.core.improvement import SIGNAL_LABELS

API = "https://api.github.com"
TASK_LABEL = "baton-task"
DEPENDABOT = "dependabot[bot]"
LOG_LIMIT = 30_000
HTTP_NOT_FOUND = 404
OK_CONCLUSIONS = {"success", "neutral", "skipped"}
REMOTE = re.compile(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$")


CiState = Literal["missing", "pending", "success", "failure"]


def git_auth_env(token: str) -> dict[str, str]:
    """github.com への git の認証を、環境変数（http.extraheader）だけで渡す。コマンドの引数や記録に出さない。"""
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
        "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
        "GIT_TERMINAL_PROMPT": "0",
    }


class GitHubError(RuntimeError):
    """GitHub の API が失敗した。GitHub が返した理由（message）を入れる。"""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


def _check(res: httpx.Response) -> httpx.Response:
    if res.is_success:
        return res
    try:
        reason = res.json().get("message", "")
    except ValueError:
        reason = res.text[:500]
    raise GitHubError(f"{res.request.method} {res.request.url.path}：{res.status_code} {reason}", res.status_code)


class GitHub:
    def __init__(self, owner: str, repo: str, token: str, transport: httpx.BaseTransport | None = None) -> None:
        self.owner = owner
        self.repo = repo
        self._token = token
        self._http = httpx.Client(
            base_url=API,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            transport=transport,
            timeout=30,
            follow_redirects=True,
        )

    @staticmethod
    def parse_remote(url: str) -> tuple[str, str]:
        found = REMOTE.search(url)
        if not found:
            raise ValueError(f"GitHub のリポジトリの URL ではない：{url}")
        return found.group(1), found.group(2)

    def _path(self, rest: str) -> str:
        return f"/repos/{self.owner}/{self.repo}{rest}"

    def _get(self, rest: str, **params: Any) -> Any:
        return _check(self._http.get(self._path(rest), params=params)).json()

    def _post(self, rest: str, body: dict[str, Any]) -> Any:
        return _check(self._http.post(self._path(rest), json=body)).json()

    # git

    @property
    def url(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}.git"

    def git_env(self) -> dict[str, str]:
        """トークンはコマンドの引数に出さず、環境変数で git に認証のヘッダーとして渡す。"""
        return os.environ | git_auth_env(self._token)

    def fetch(self, repo: Path) -> None:
        subprocess.run(
            ["git", "fetch", "-q", self.url, "+refs/heads/*:refs/remotes/origin/*"],
            cwd=repo,
            env=self.git_env(),
            check=True,
            capture_output=True,
        )

    def push(self, worktree: Path, branch: str) -> str:
        """HEAD を branch に push する（上書き）。"""
        subprocess.run(
            ["git", "push", "-q", "--force", self.url, f"HEAD:refs/heads/{branch}"],
            cwd=worktree,
            env=self.git_env(),
            check=True,
            capture_output=True,
        )
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=worktree, capture_output=True, text=True, check=True)
        return out.stdout.strip()

    # Issue と PR

    def ensure_issue(self, title: str, body: str) -> int:
        for issue in self._get("/issues", labels=TASK_LABEL, state="all", per_page=100):
            if issue["title"] == title and not issue.get("pull_request"):
                return int(issue["number"])
        return int(self._post("/issues", {"title": title, "body": body, "labels": [TASK_LABEL]})["number"])

    def open_issue(self, title: str, body: str, labels: list[str]) -> int:
        """Issue を立てる（試しの道具が、人の代わりに入口の Issue を立てるとき）。"""
        return int(self._post("/issues", {"title": title, "body": body, "labels": labels})["number"])

    def signals(self) -> list[dict[str, Any]]:
        """運用のシグナル：開いている、ラベル buildia（前の名前の application-creator・baton も）の Issue。

        PR は除く（11.1）。
        """
        found: dict[int, dict[str, Any]] = {}
        for label in SIGNAL_LABELS:
            try:
                issues = self._get("/issues", labels=label, state="open", per_page=100)
            except GitHubError as exc:
                if exc.status == HTTP_NOT_FOUND:
                    raise RepoGoneError(str(exc)) from exc  # リポジトリが消えた（11.5 節）
                raise
            for i in issues:
                found.setdefault(int(i["number"]), i)
        return [
            {"number": number, "title": i["title"], "body": i.get("body") or "", "created_at": i.get("created_at")}
            for number, i in sorted(found.items())
            if not i.get("pull_request")
        ]

    def add_label(self, issue: int, label: str) -> None:
        self._post(f"/issues/{issue}/labels", {"labels": [label]})

    def comment(self, issue: int, body: str) -> None:
        self._post(f"/issues/{issue}/comments", {"body": body})

    def close_issue(self, issue: int, body: str) -> None:
        """コメントを書いて閉じる。PR の「Closes #n」で GitHub が閉じるのは少し遅れて行われるので、待たずに閉じる。"""
        self.comment(issue, body)
        _check(self._http.patch(self._path(f"/issues/{issue}"), json={"state": "closed", "state_reason": "completed"}))

    def dependabot_prs(self) -> list[dict[str, Any]]:
        """Dependabot が作った、開いている PR（基本設計書 11.1 節）。"""
        return [
            {"number": int(p["number"]), "title": p["title"], "branch": p["head"]["ref"], "sha": p["head"]["sha"]}
            for p in self._get("/pulls", state="open", per_page=100)
            if (p.get("user") or {}).get("login") == DEPENDABOT
        ]

    def close_pr(self, pr: int, body: str) -> None:
        """コメントを書いて閉じる（改善項目で取り込んだ Dependabot の PR）。マージはしない。"""
        self.comment(pr, body)
        _check(self._http.patch(self._path(f"/pulls/{pr}"), json={"state": "closed"}))

    def set_pr_base(self, pr: int, base: str) -> None:
        _check(self._http.patch(self._path(f"/pulls/{pr}"), json={"base": base}))

    def set_pr_body(self, pr: int, body: str) -> None:
        _check(self._http.patch(self._path(f"/pulls/{pr}"), json={"body": body}))

    def ensure_pr(self, branch: str, title: str, body: str, base: str = "main") -> int:
        for pr in self._get("/pulls", state="open", head=f"{self.owner}:{branch}", per_page=100):
            if pr["head"]["ref"] == branch:
                return int(pr["number"])
        return int(self._post("/pulls", {"title": title, "head": branch, "base": base, "body": body})["number"])

    # CI とマージ

    def ci_status(self, sha: str) -> tuple[CiState, str]:
        """そのコミットの GitHub Actions のワークフローの結果（PAT の Actions: read で読める）。

        ワークフローが 1 つも無ければ missing（まだ始まっていないか、push で動くワークフローが無い）。
        すべてのワークフローが終わるまで pending。落ちたら、落ちたジョブのログ（末尾）を返す。
        """
        runs = self._get("/actions/runs", head_sha=sha, per_page=100)["workflow_runs"]
        if not runs:
            return "missing", ""
        if any(r["status"] != "completed" for r in runs):
            return "pending", ""
        failed = [r for r in runs if r["conclusion"] not in OK_CONCLUSIONS]
        if not failed:
            return "success", ""
        return "failure", "\n".join(self._failed_jobs(r["id"], r["name"]) for r in failed)

    def _failed_jobs(self, run_id: int, name: str) -> str:
        parts = []
        for job in self._get(f"/actions/runs/{run_id}/jobs", per_page=100)["jobs"]:
            if job.get("conclusion") in OK_CONCLUSIONS:
                continue
            parts.append(f"== ジョブ「{name} / {job['name']}」：{job.get('conclusion')}")
            res = self._http.get(self._path(f"/actions/jobs/{job['id']}/logs"))
            if res.status_code == 200:
                # 行の頭の時刻は消す（実装役に読みやすく、フィンガープリントを安定させる）
                parts.append(strip_line_stamps(res.text)[-LOG_LIMIT:])
        return "\n".join(parts)

    def run_log(self, run_id: int) -> str:
        """ワークフローの実行 1 つの、落ちたジョブのログ（改善項目の入口の Issue から。基本設計書 11.1 節）。"""
        return self._failed_jobs(run_id, f"実行 {run_id}")

    def merge(self, pr: int, sha: str) -> None:
        head = self._get(f"/pulls/{pr}")["head"]["sha"]
        if head != sha:
            raise MergeRefusedError(f"PR の先端（{head[:7]}）が、CI を確かめたコミット（{sha[:7]}）と違う")
        state, _ = self.ci_status(sha)
        if state != "success":
            raise MergeRefusedError(f"CI が合格していない（{state}）")
        _check(self._http.put(self._path(f"/pulls/{pr}/merge"), json={"merge_method": "squash", "sha": sha}))

    def login(self) -> str:
        """この PAT の持ち主（リポジトリを作る先）。"""
        return str(_check(self._http.get("/user")).json()["login"])

    def issue(self, number: int) -> dict[str, Any]:
        result: dict[str, Any] = self._get(f"/issues/{number}")
        return result

    def comments(self, number: int) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = self._get(f"/issues/{number}/comments", per_page=100)
        return result

    def pull(self, number: int) -> dict[str, Any]:
        result: dict[str, Any] = self._get(f"/pulls/{number}")
        return result

    def default_branch(self) -> str:
        """リポジトリの既定のブランチ（取り込むとき。11.3 節）。読めなければ GitHubError。"""
        return str(_check(self._http.get(self._path(""))).json()["default_branch"])

    def clone(self, path: Path) -> None:
        """リポジトリを path に clone する（トークンは環境変数で渡す）。"""
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "-q", self.url, str(path)], env=self.git_env(), check=True, capture_output=True)

    def create_repo(self, name: str, description: str) -> None:
        """プロダクトのリポジトリを作る（private）。"""
        _check(self._http.post("/user/repos", json={"name": name, "description": description, "private": True}))
