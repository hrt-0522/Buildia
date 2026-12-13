"""tools/check_commit_emails.py：コミットのメールアドレスを noreply に限る（#225、ADR 0062）。"""

import os
import subprocess
from pathlib import Path

import check_commit_emails as emails
import pytest


@pytest.mark.parametrize(
    "address",
    [
        "77101897+hrt-0522@users.noreply.github.com",
        "49699333+dependabot[bot]@users.noreply.github.com",
        "noreply@github.com",
        "noreply@anthropic.com",
        "NoReply@GitHub.com",
    ],
)
def test_noreply_addresses_are_allowed(address: str) -> None:
    assert emails.allowed(address)


@pytest.mark.parametrize(
    "address",
    [
        "someone@gmail.com",
        "buildia@localhost",
        "users.noreply.github.com",
        "x@users.noreply.github.com.evil.example",
        "",
    ],
)
def test_other_addresses_are_not(address: str) -> None:
    assert not emails.allowed(address)


def _git(repo: Path, *args: str, name: str, email: str) -> None:
    ident = ["-c", f"user.name={name}", "-c", f"user.email={email}"]
    subprocess.run(["git", *ident, *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "base", name="a", email="a@example.com")
    subprocess.run(["git", "tag", "base"], cwd=tmp_path, check=True)
    return tmp_path


def test_the_range_reports_only_commits_after_the_base(repo: Path) -> None:
    ok = "77101897+hrt-0522@users.noreply.github.com"
    _git(repo, "commit", "-q", "--allow-empty", "-m", "good", name="h", email=ok)
    assert emails.problems(repo, "base..HEAD") == []
    _git(repo, "commit", "-q", "--allow-empty", "-m", "bad", name="h", email="me@gmail.com")
    found = emails.problems(repo, "base..HEAD")
    assert len(found) == 2  # 作者と記録者
    assert all("me@gmail.com" in p for p in found)


def test_the_committer_is_checked_too(repo: Path) -> None:
    ok = "noreply@anthropic.com"
    subprocess.run(
        ["git", "-c", "user.name=c", "-c", "user.email=me@gmail.com", "commit", "-q", "--allow-empty", "-m", "x"],
        cwd=repo,
        check=True,
        env={**os.environ, "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": ok},
    )
    found = emails.problems(repo, "base..HEAD")
    assert len(found) == 1
    assert "記録者" in found[0]


def test_main_exits_nonzero_on_a_problem(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _git(repo, "commit", "-q", "--allow-empty", "-m", "bad", name="h", email="me@gmail.com")
    monkeypatch.chdir(repo)
    assert emails.main(["base..HEAD"]) == 1
    assert emails.main(["HEAD..HEAD"]) == 0
