"""Claude Code のクラウドのセッションとのつなぎ（M19、基本設計書 9.5、ADR 0060）。ランナーだけが使う。

- 予定タスク（routine）の /fire を呼んで、役のセッションを 1 つ起こす。断られた理由は型で返す
- 指示書の枝（ac/task-<ID>）を、作業ツリーを動かさずに作って push する
- 結果の枝（claude/<ID>）を待ち、取ってくる

/fire の鍵は人が claude.ai の画面で作り、キーチェーンに「URL と鍵」を空白で区切って置く。
"""

import os
import subprocess
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

import httpx

from buildia.adapters.keychain import CLOUD_ROUTINE_SERVICE, read_secret
from buildia.core.cloud_task import TASK_FILE, CloudTask, task_branch

ROUTINE_SERVICE = CLOUD_ROUTINE_SERVICE  # 無ければ前の名前（application-creator-cloud-routine）を読む
FIRE_BETA = "experimental-cc-routine-2026-04-01"
API_VERSION = "2023-06-01"
HTTP_OK = 200
HTTP_TOO_MANY = 429
HTTP_UNAUTHORIZED = (401, 403)
DEFAULT_RETRY_S = 60 * 60  # 回数の上限は 1 時間あたり。戻る時刻が分からなければ 1 時間待つ

FireKind = Literal["started", "rate_limited", "unauthorized", "refused"]


@dataclass(frozen=True)
class FireOutcome:
    kind: FireKind
    session_id: str | None = None
    session_url: str | None = None
    retry_after_s: float | None = None
    detail: str = ""


class Routine(Protocol):
    def fire(self, text: str) -> FireOutcome: ...


def parse_fire(status: int, body: dict[str, object], retry_after: str | None) -> FireOutcome:
    """/fire の答えを型にする。答えの形は試し（#192）で確かめたもの。"""
    if status == HTTP_OK:
        sid, url = body.get("claude_code_session_id"), body.get("claude_code_session_url")
        return FireOutcome("started", session_id=str(sid) if sid else None, session_url=str(url) if url else None)
    if status == HTTP_TOO_MANY:
        try:
            wait = float(retry_after) if retry_after else DEFAULT_RETRY_S
        except ValueError:
            wait = DEFAULT_RETRY_S
        return FireOutcome("rate_limited", retry_after_s=wait, detail=str(body)[:300])
    if status in HTTP_UNAUTHORIZED:
        return FireOutcome("unauthorized", detail=f"{status}：鍵が無効か取り消された")
    return FireOutcome("refused", detail=f"{status}：{str(body)[:300]}")


class HttpRoutine:
    """本物の予定タスク。鍵は記録に出さない。"""

    def __init__(self, url: str, token: str, client: httpx.Client | None = None) -> None:
        self.url = url
        self._token = token
        self._client = client or httpx.Client(timeout=30)

    def fire(self, text: str) -> FireOutcome:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "anthropic-beta": FIRE_BETA,
            "anthropic-version": API_VERSION,
        }
        try:
            response = self._client.post(self.url, headers=headers, json={"text": text})
        except httpx.HTTPError as error:
            return FireOutcome("refused", detail=f"届かない：{type(error).__name__}")
        try:
            body = response.json()
        except ValueError:
            body = {}
        return parse_fire(
            response.status_code, body if isinstance(body, dict) else {}, response.headers.get("retry-after")
        )


def routine_from_keychain(service: str = ROUTINE_SERVICE) -> HttpRoutine:
    url, token = read_secret(service).split(maxsplit=1)
    return HttpRoutine(url, token)


GitEnv = Mapping[str, str] | None


def _env(extra: GitEnv) -> dict[str, str] | None:
    return {**os.environ, **extra} if extra else None


def _git(repo: Path, *args: str, env: dict[str, str] | None = None, stdin: str | None = None) -> str:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True, env=env, input=stdin)
    return done.stdout.strip()


def push_task(worktree: Path, task: CloudTask, remote: str = "origin", auth: GitEnv = None) -> str:
    """基準のコミットの上に task.json だけを足したコミットを作り、指示書の枝に push する。そのコミットを返す。

    作業ツリーとその index には触らない（一時の index を使う）。前の回の枝があれば上書きする（書くのはランナーだけ）。
    """
    blob = _git(worktree, "hash-object", "-w", "--stdin", stdin=task.model_dump_json(indent=2) + "\n")
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        _git(worktree, "read-tree", task.base_commit, env=env)
        _git(worktree, "update-index", "--add", "--cacheinfo", f"100644,{blob},{TASK_FILE}", env=env)
        tree = _git(worktree, "write-tree", env=env)
    ident = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Buildia",
        "GIT_AUTHOR_EMAIL": "runner@buildia.invalid",
        "GIT_COMMITTER_NAME": "Buildia",
        "GIT_COMMITTER_EMAIL": "runner@buildia.invalid",
    }
    commit = _git(worktree, "commit-tree", tree, "-p", task.base_commit, "-m", f"task: {task.run_id}", env=ident)
    _git(worktree, "push", "-q", "--force", remote, f"{commit}:refs/heads/{task_branch(task.run_id)}", env=_env(auth))
    return commit


def remote_head(worktree: Path, branch: str, remote: str = "origin", auth: GitEnv = None) -> str | None:
    out = _git(worktree, "ls-remote", remote, f"refs/heads/{branch}", env=_env(auth))
    return out.split()[0] if out else None


def delete_remote_branch(worktree: Path, branch: str, remote: str = "origin", auth: GitEnv = None) -> None:
    if remote_head(worktree, branch, remote, auth):
        _git(worktree, "push", "-q", remote, "--delete", branch, env=_env(auth))


def fetch_commit(worktree: Path, branch: str, remote: str = "origin", auth: GitEnv = None) -> str:
    _git(worktree, "fetch", "-q", remote, f"refs/heads/{branch}", env=_env(auth))
    return _git(worktree, "rev-parse", "FETCH_HEAD")


def is_ancestor(worktree: Path, older: str, newer: str) -> bool:
    done = subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], cwd=worktree, check=False)
    return done.returncode == 0


def changed_between(worktree: Path, older: str, newer: str) -> list[str]:
    return [p for p in _git(worktree, "diff", "--name-only", "--no-renames", older, newer).splitlines() if p]


def show(worktree: Path, commit: str, path: str) -> str | None:
    done = subprocess.run(
        ["git", "show", f"{commit}:{path}"], cwd=worktree, capture_output=True, text=True, check=False
    )
    return done.stdout if done.returncode == 0 else None


def apply_diff(worktree: Path, older: str, newer: str, exclude: list[str]) -> None:
    """older から newer への差分を、作業ツリーにコミットせずに重ねる（exclude のパスは除く）。"""
    specs = ["--", ".", *(f":(exclude){p}" for p in exclude)]
    patch = subprocess.run(
        ["git", "diff", "--binary", "--no-renames", older, newer, *specs], cwd=worktree, capture_output=True, check=True
    ).stdout
    if patch:
        subprocess.run(["git", "apply", "--whitespace=nowarn", "-"], cwd=worktree, input=patch, check=True)
