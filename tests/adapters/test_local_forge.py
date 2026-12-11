"""手元の git だけで動く Forge（評価の実験用、#117）：PR はブランチ、CI は渡したもの、マージは squash。"""

import subprocess
from pathlib import Path

import pytest

from application_creator.adapters.local_forge import LocalForge, clone, init_origin
from application_creator.core.errors import MergeRefusedError


def commit(repo: Path, rel: str, text: str) -> None:
    (repo / rel).write_text(text, encoding="utf-8")
    ident = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", *ident, "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", *ident, "commit", "-q", "-m", rel], cwd=repo, check=True)


def test_pr_ci_and_merge_on_a_local_origin(tmp_path: Path) -> None:
    origin = tmp_path / "origin.git"
    init_origin(origin, {"README.md": "# 試し\n"})
    seen: list[tuple[str, bool]] = []

    def ci(sha: str, checkout: Path) -> tuple[int, str]:
        ok = (checkout / "ok.txt").exists()
        seen.append((sha, ok))
        return (0 if ok else 1), "log"

    forge = LocalForge(origin, ci, workdir=tmp_path / "forge")
    work = clone(origin, tmp_path / "work")
    subprocess.run(["git", "checkout", "-q", "-b", "feature/x"], cwd=work, check=True)
    commit(work, "bad.txt", "x")
    bad = forge.push(work, "feature/x")
    pr = forge.ensure_pr("feature/x", "feat: x", "本文")
    assert forge.ensure_pr("feature/x", "feat: x", "本文") == pr
    assert forge.ci_status(bad) == ("failure", "log")
    with pytest.raises(MergeRefusedError, match="CI が合格していない"):
        forge.merge(pr, bad)
    commit(work, "ok.txt", "ok")
    good = forge.push(work, "feature/x")
    assert forge.ci_status(good)[0] == "success"
    assert forge.ci_status(good)[0] == "success"
    assert len(seen) == 2  # 同じコミットの CI は 1 回だけ
    forge.merge(pr, good)
    main = clone(origin, tmp_path / "main")
    assert (main / "ok.txt").read_text(encoding="utf-8") == "ok"
    assert not (tmp_path / "forge").exists() or not list((tmp_path / "forge").iterdir())  # CI とマージの clone は消す
