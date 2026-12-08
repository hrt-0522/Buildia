"""コンテナを使うテストの準備。Docker が無ければ飛ばす。

CI では APPLICATION_CREATOR_REQUIRE_DOCKER=1 で、飛ばさずに落とす。
"""

import os
import subprocess
from pathlib import Path

import pytest

from application_creator.adapters.git import add_worktree
from application_creator.adapters.images import build_agent_image

TEST_IMAGE = "application-creator-agent:test"


def docker_available() -> bool:
    try:
        return subprocess.run(["docker", "info"], capture_output=True, check=False, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@pytest.fixture(scope="session")
def agent_image() -> str:
    if not docker_available():
        if os.environ.get("APPLICATION_CREATOR_REQUIRE_DOCKER") == "1":
            pytest.fail("Docker が使えない（APPLICATION_CREATOR_REQUIRE_DOCKER=1）")
        pytest.skip("Docker が使えない")
    build_agent_image(TEST_IMAGE, install_sdk=False, install_emulator=False)
    return TEST_IMAGE


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def worktree(tmp_path: Path) -> Path:
    """試しのリポジトリと、その作業ツリー（実行ごとに 1 つ）。"""
    repo = tmp_path / "repo"
    for rel, text in {
        "src/app.py": "def add(a, b):\n    return a + b\n",
        "tests/test_app.py": "from app import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        ".github/workflows/ci.yml": "name: ci\n",
        "docs/baton/F001/design.md": "# 設計\n",
        "README.md": "# 試し\n",
    }.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "init")
    wt = tmp_path / "wt"
    add_worktree(repo, wt, branch="feature/F001-T001-try", base="main")
    # コンテナはふつうのユーザー（uid 1000）で動く。Mac（Colima）ではそのまま書けるが、
    # Linux でテストを動かす人（root や CI の runner）とは uid が違うので、書けるようにしておく
    subprocess.run(["chmod", "-R", "a+rwX", str(wt)], check=True)
    return wt
