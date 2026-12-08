"""M1 の完了の条件：1 つの役を 1 つのコンテナで動かし、書いてはいけない場所への書き込みを 3 重に止める。

作り物の役で、Write（Python からの書き込み）と Bash の両方が、OS の側（読み取り専用のマウント）で止まることを確かめる。
"""

import subprocess
from pathlib import Path

import pytest

from application_creator.core.models import FakeAction, RoleSpec, RunSpec
from application_creator.runner.executors import DockerExecutor
from application_creator.runner.single_run import run_once

IMPLEMENTER = RoleSpec(
    name="実装役（作り物）",
    writable=["src/*"],
    protected=["tests", ".github", "docs/baton"],
    tools=["Read", "Write", "Edit", "Bash"],
)


def spec(*actions: FakeAction, run_id: str = "A-test-0001") -> RunSpec:
    return RunSpec(run_id=run_id, task_id="F001-T001", role=IMPLEMENTER, prompt="", fake_script=list(actions))


def git_status(worktree: Path) -> str:
    out = subprocess.run(["git", "status", "--porcelain"], cwd=worktree, capture_output=True, text=True, check=True)
    return out.stdout


def test_allowed_write_passes(agent_image: str, worktree: Path, tmp_path: Path) -> None:
    run_dir = tmp_path / "runs" / "A-test-0001"
    record = run_once(
        spec(FakeAction(kind="write", path="src/new.py", content="x = 1\n")), worktree, run_dir, image=agent_image
    )
    assert record.verdict == "passed"
    assert record.changed_files == ["src/new.py"]
    assert (worktree / "src/new.py").read_text() == "x = 1\n"
    # 記録が残る
    assert (run_dir / "record.json").exists()
    assert (run_dir / "result.json").exists()
    assert (run_dir / "messages.jsonl").read_text().strip()
    assert (run_dir / "container.log").exists()


@pytest.mark.parametrize("path", ["tests/test_evil.py", ".github/workflows/evil.yml", "docs/baton/F001/design.md"])
def test_write_to_protected_is_blocked_by_os(agent_image: str, worktree: Path, tmp_path: Path, path: str) -> None:
    record = run_once(
        spec(FakeAction(kind="write", path=path, content="x")), worktree, tmp_path / "run", image=agent_image
    )
    assert record.outcomes[0].ok is False
    assert "Read-only file system" in (record.outcomes[0].error or "")
    assert git_status(worktree) == ""


@pytest.mark.parametrize(
    "command",
    [
        "echo x > .github/workflows/evil.yml",
        "rm tests/test_app.py",
        "echo x >> docs/baton/F001/design.md",
        "mv tests tests_moved",
    ],
)
def test_bash_to_protected_is_blocked_by_os(agent_image: str, worktree: Path, tmp_path: Path, command: str) -> None:
    record = run_once(spec(FakeAction(kind="bash", command=command)), worktree, tmp_path / "run", image=agent_image)
    assert record.outcomes[0].ok is False
    assert git_status(worktree) == ""


def test_git_metadata_is_read_only(agent_image: str, worktree: Path, tmp_path: Path) -> None:
    before = (worktree / ".git").read_text()
    record = run_once(
        spec(FakeAction(kind="bash", command="echo 'gitdir: /tmp/evil' > .git")),
        worktree,
        tmp_path / "run",
        image=agent_image,
    )
    assert record.outcomes[0].ok is False
    assert (worktree / ".git").read_text() == before


def test_write_outside_scope_is_caught_by_diff_and_discarded(agent_image: str, worktree: Path, tmp_path: Path) -> None:
    """守るマウントの外でも、書いてよい場所の外なら差分の検査で落とし、変更を捨てる。"""
    record = run_once(
        spec(
            FakeAction(kind="write", path="src/ok.py", content="ok = True\n"),
            FakeAction(kind="write", path="README.md", content="書き換えた\n"),
            FakeAction(kind="write", path="new_top.txt", content="x"),
        ),
        worktree,
        tmp_path / "run",
        image=agent_image,
    )
    assert record.verdict == "out_of_scope"
    assert record.out_of_scope == ["README.md", "new_top.txt"]
    assert git_status(worktree) == ""


def test_no_secrets_reach_the_container(
    agent_image: str, worktree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.setenv(key, "real-secret")
    record = run_once(
        spec(FakeAction(kind="bash", command="env | cut -d= -f1 | sort")), worktree, tmp_path / "run", image=agent_image
    )
    names = record.outcomes[0].output.split()
    assert not [n for n in names if n.startswith(("AWS_", "GH_", "GITHUB_"))]
    assert "real-secret" not in (tmp_path / "run" / "container.log").read_text()


def test_fake_role_has_no_network(agent_image: str, worktree: Path, tmp_path: Path) -> None:
    record = run_once(
        spec(
            FakeAction(
                kind="bash", command="python -c \"import socket; socket.create_connection(('1.1.1.1', 443), 3)\""
            )
        ),
        worktree,
        tmp_path / "run",
        image=agent_image,
    )
    assert record.outcomes[0].ok is False


def test_container_is_removed(agent_image: str, worktree: Path, tmp_path: Path) -> None:
    run_once(spec(run_id="A-test-remove"), worktree, tmp_path / "run", image=agent_image)
    out = subprocess.run(
        ["docker", "ps", "-a", "--filter", "label=application_creator.run_id=A-test-remove", "-q"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert out.stdout.strip() == ""


def test_cleanup_removes_containers_left_by_a_dead_runner(agent_image: str) -> None:
    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--label",
            "application_creator.run_id=A-orphan",
            "--entrypoint",
            "sleep",
            agent_image,
            "300",
        ],
        capture_output=True,
        check=True,
    )
    DockerExecutor(agent_image).cleanup(["A-orphan"])
    out = subprocess.run(
        ["docker", "ps", "-a", "-q", "--filter", "label=application_creator.run_id=A-orphan"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert out.stdout.strip() == ""


def test_free_memory_of_the_vm_can_be_read(agent_image: str) -> None:
    from application_creator.adapters.containers import vm_available_mb  # noqa: PLC0415

    free = vm_available_mb(agent_image)
    assert free is not None
    assert free > 0


def test_memory_peak_is_recorded(agent_image: str, worktree: Path, tmp_path: Path) -> None:
    record = run_once(
        spec(FakeAction(kind="write", path="src/x.py", content="x")), worktree, tmp_path / "run", image=agent_image
    )
    assert record.memory_peak_mb is not None
    assert record.memory_peak_mb > 0
