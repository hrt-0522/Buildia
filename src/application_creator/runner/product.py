"""プロダクトのリポジトリを作る（最初の機能のとき。基本設計書 4.1 節）。"""

import subprocess
import time
from pathlib import Path
from typing import Protocol


class RepoHost(Protocol):
    @property
    def url(self) -> str: ...

    def create_repo(self, name: str, description: str) -> None: ...

    def push(self, worktree: Path, branch: str) -> str: ...


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)


def init_product_repo(host: RepoHost, path: Path, description: str, retries: int = 10, name: str | None = None) -> None:
    """GitHub にリポジトリ（名前は name。無ければフォルダの名前。private）を作り、path に最初のコミットを置いて
    main に push する。

    path がもうあれば何もしない（上書きしない）。
    """
    if path.exists():
        raise FileExistsError(f"{path} はもうある。新しいプロダクトは、まだ無いフォルダを指定する")
    name = name or path.name
    host.create_repo(name, description)
    path.mkdir(parents=True)
    (path / "README.md").write_text(
        f"# {name}\n\n{description}\n\nApplication Creator が作るプロダクト。\n", encoding="utf-8"
    )
    ident = ["-c", "user.name=application-creator", "-c", "user.email=application-creator@localhost"]
    _git(path, "init", "-q", "-b", "main")
    _git(path, *ident, "add", "-A")
    _git(path, *ident, "commit", "-q", "-m", "chore: プロダクトのリポジトリを作る")
    _git(path, "remote", "add", "origin", host.url)
    for n in range(retries):  # 作った直後のリポジトリは、push を受けるまで少しかかることがある
        try:
            host.push(path, "main")
            break
        except subprocess.CalledProcessError:
            if n == retries - 1:
                raise
            time.sleep(3)
    _git(path, "update-ref", "refs/remotes/origin/main", "HEAD")  # push したものと同じ。秘密を使う fetch をしない
