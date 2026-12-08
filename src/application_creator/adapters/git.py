"""git の操作（作業ツリーの作成、変わったファイルの一覧、変更を捨てる）。"""

import subprocess
from pathlib import Path


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)
    return done.stdout


def _git_ok(cwd: Path, *args: str) -> bool:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=False).returncode == 0


def add_worktree(repo: Path, path: Path, branch: str, base: str) -> None:
    """repo の base から branch を切り、path に作業ツリーを作る。"""
    _git(repo, "worktree", "add", "-q", "-b", branch, str(path), base)


def add_detached(repo: Path, path: Path, commit: str) -> None:
    """repo の commit を、ブランチを作らずに path に出す（確かめるためだけの一時の作業ツリー）。"""
    remove_worktree(repo, path)
    _git(repo, "worktree", "add", "-q", "--detach", str(path), commit)


def remove_worktree(repo: Path, path: Path) -> None:
    if path.exists():
        _git(repo, "worktree", "remove", "--force", str(path))
    _git(repo, "worktree", "prune")


def changed_files(worktree: Path) -> list[str]:
    """最後のコミットから変わったファイル（追跡していない新しいファイルも含む）。名前の変更は元と先の両方。"""
    out = _git(worktree, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    entries = out.split("\0")
    files: set[str] = set()
    i = 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if len(entry) < 4:
            continue
        status, path = entry[:2], entry[3:]
        files.add(path)
        if "R" in status or "C" in status:
            files.add(entries[i])
            i += 1
    return sorted(files)


def changed_since(worktree: Path, ref: str) -> list[str]:
    """ref から枝分かれしてから、このブランチのコミットで変えたファイル（ref の側の変更は入れない）。"""
    base = _git(worktree, "merge-base", "HEAD", ref).strip()
    return [p for p in _git(worktree, "diff", "--name-only", "-z", base, "HEAD").split("\0") if p]


def differs_from(worktree: Path, ref: str) -> list[str]:
    """ref と HEAD で中身が違うファイル（枝分かれの位置ではなく、今の中身どうしを比べる）。"""
    return [p for p in _git(worktree, "diff", "--name-only", "-z", ref, "HEAD").split("\0") if p]


def restore(worktree: Path, paths: list[str]) -> None:
    """paths だけを最後のコミットの状態に戻す（コミットに無い新しいファイルは消す）。"""
    for rel in paths:
        if _git_ok(worktree, "cat-file", "-e", f"HEAD:{rel}"):
            _git(worktree, "checkout", "-q", "HEAD", "--", rel)
        else:
            (worktree / rel).unlink(missing_ok=True)


def discard_changes(worktree: Path) -> None:
    """最後のコミットの状態に戻す（無視しているファイルは残す）。"""
    _git(worktree, "reset", "-q", "--hard")
    _git(worktree, "clean", "-q", "-fd")


def init_repo(path: Path) -> None:
    """空のリポジトリを作り、最初の（空の）コミットを置く。対話のフォルダのように、外のリポジトリを持たないもの。"""
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    commit_all(path, "chore(application-creator): 始め")


def commit_all(worktree: Path, message: str) -> None:
    """変更をすべてコミットする。変更が無くても、ノードの切れ目として空のコミットを残す。"""
    _git(worktree, "add", "-A")
    ident = ["-c", "user.name=application-creator", "-c", "user.email=application-creator@localhost"]
    _git(worktree, *ident, "commit", "-q", "--allow-empty", "--no-verify", "-m", message)


def show_file(repo: Path, ref: str, path: str) -> bytes | None:
    """ref の path の中身（無ければ None）。作業ツリーを変えずに読む。"""
    done = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=repo, capture_output=True, check=False)
    return done.stdout if done.returncode == 0 else None


def rev_parse(repo: Path, ref: str) -> str:
    return _git(repo, "rev-parse", ref).strip()


def head(worktree: Path) -> str:
    return _git(worktree, "rev-parse", "HEAD").strip()


def reset_hard(worktree: Path, commit: str) -> None:
    """コミットまで戻す（そのあとの変更とコミットを捨てる）。"""
    _git(worktree, "reset", "-q", "--hard", commit)
    _git(worktree, "clean", "-q", "-fd")


def remote_url(repo: Path, name: str) -> str:
    done = subprocess.run(["git", "remote", "get-url", name], cwd=repo, capture_output=True, text=True, check=False)
    return done.stdout.strip() if done.returncode == 0 else ""


def fetch(repo: Path, remote: str) -> None:
    _git(repo, "fetch", "-q", remote)


def merge(worktree: Path, ref: str) -> tuple[str, list[str]]:
    """ref を取り込む。("up_to_date" | "merged" | "conflict", コンフリクトしたファイル)。

    コンフリクトしたら、印（<<<<<<< など）が残ったまま、取り込みの途中の状態で返す。
    """
    ident = ["-c", "user.name=application-creator", "-c", "user.email=application-creator@localhost"]
    before = head(worktree)
    done = subprocess.run(
        ["git", *ident, "merge", "--no-edit", "-m", f"chore(application-creator): {ref} を取り込む", ref],
        cwd=worktree,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode == 0:
        return ("up_to_date" if head(worktree) == before else "merged"), []
    files = _git(worktree, "diff", "--name-only", "--diff-filter=U").split()
    if not files:
        raise RuntimeError(f"git merge が失敗した：{done.stderr.strip()}")
    return "conflict", sorted(files)


def with_markers(worktree: Path, files: list[str]) -> list[str]:
    """コンフリクトの印が残っているファイル。"""
    left = []
    for rel in files:
        path = worktree / rel
        if path.exists() and any(
            line.startswith(("<<<<<<< ", ">>>>>>> ")) or line == "======="
            for line in path.read_text(errors="replace").splitlines()
        ):
            left.append(rel)
    return left
