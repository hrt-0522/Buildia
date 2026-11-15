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

API = "https://api.github.com"
TASK_LABEL = "baton-task"
LOG_LIMIT = 30_000
OK_CONCLUSIONS = {"success", "neutral", "skipped"}
REMOTE = re.compile(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$")


CiState = Literal["pending", "success", "failure"]


class MergeRefusedError(RuntimeError):
    pass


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
        res = self._http.get(self._path(rest), params=params)
        res.raise_for_status()
        return res.json()

    def _post(self, rest: str, body: dict[str, Any]) -> Any:
        res = self._http.post(self._path(rest), json=body)
        res.raise_for_status()
        return res.json()

    # git

    @property
    def url(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}.git"

    def git_env(self) -> dict[str, str]:
        """トークンはコマンドの引数に出さず、環境変数で git に認証のヘッダーとして渡す。"""
        basic = base64.b64encode(f"x-access-token:{self._token}".encode()).decode()
        return os.environ | {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
            "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
            "GIT_TERMINAL_PROMPT": "0",
        }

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

    def comment(self, issue: int, body: str) -> None:
        self._post(f"/issues/{issue}/comments", {"body": body})

    def ensure_pr(self, branch: str, title: str, body: str, base: str = "main") -> int:
        for pr in self._get("/pulls", state="open", head=f"{self.owner}:{branch}", per_page=100):
            if pr["head"]["ref"] == branch:
                return int(pr["number"])
        return int(self._post("/pulls", {"title": title, "head": branch, "base": base, "body": body})["number"])

    # CI とマージ

    def ci_status(self, sha: str) -> tuple[CiState, str]:
        runs = self._get(f"/commits/{sha}/check-runs", per_page=100)["check_runs"]
        if not runs or any(r["status"] != "completed" for r in runs):
            return "pending", ""
        failed = [r for r in runs if r["conclusion"] not in OK_CONCLUSIONS]
        if not failed:
            return "success", ""
        parts = []
        for r in failed:
            parts.append(f"== チェック「{r['name']}」：{r['conclusion']}")
            if (r.get("app") or {}).get("slug") == "github-actions":
                res = self._http.get(self._path(f"/actions/jobs/{r['id']}/logs"))
                if res.status_code == 200:
                    parts.append(res.text[-LOG_LIMIT:])
        return "failure", "\n".join(parts)

    def merge(self, pr: int, sha: str) -> None:
        head = self._get(f"/pulls/{pr}")["head"]["sha"]
        if head != sha:
            raise MergeRefusedError(f"PR の先端（{head[:7]}）が、CI を確かめたコミット（{sha[:7]}）と違う")
        state, _ = self.ci_status(sha)
        if state != "success":
            raise MergeRefusedError(f"CI が合格していない（{state}）")
        res = self._http.put(self._path(f"/pulls/{pr}/merge"), json={"merge_method": "squash", "sha": sha})
        res.raise_for_status()

    def login(self) -> str:
        """この PAT の持ち主（リポジトリを作る先）。"""
        res = self._http.get("/user")
        res.raise_for_status()
        return str(res.json()["login"])

    def issue(self, number: int) -> dict[str, Any]:
        result: dict[str, Any] = self._get(f"/issues/{number}")
        return result

    def comments(self, number: int) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = self._get(f"/issues/{number}/comments", per_page=100)
        return result

    def pull(self, number: int) -> dict[str, Any]:
        result: dict[str, Any] = self._get(f"/pulls/{number}")
        return result

    def create_repo(self, name: str, description: str) -> None:
        """プロダクトのリポジトリを作る（private）。"""
        res = self._http.post("/user/repos", json={"name": name, "description": description, "private": True})
        res.raise_for_status()
