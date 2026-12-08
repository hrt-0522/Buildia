"""マウントの元は、作業ツリーと実行の記録の場所の下だけにする。

Colima がコンテナに見せるのはホームの下（と /tmp/colima）だけで、macOS の一時フォルダ（/var/folders/…）は見えない。
"""

import subprocess
from pathlib import Path

from application_creator.adapters.containers import ContainerOutcome, ContainerSpec
from application_creator.core.models import RoleSpec, RunSpec
from application_creator.runner.single_run import run_once


class Recorder:
    def __init__(self) -> None:
        self.specs: list[ContainerSpec] = []

    def run(self, spec: ContainerSpec, timeout_s: float) -> ContainerOutcome:
        self.specs.append(spec)
        return ContainerOutcome(exit_code=1, logs="", timed_out=False)


def test_mount_sources_stay_under_worktree_or_run_dir(tmp_path: Path) -> None:
    worktree = tmp_path / "work" / "wt"
    worktree.mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=worktree, check=True)
    run_dir = tmp_path / "runs" / "A-1"
    containers = Recorder()
    spec = RunSpec(run_id="A-1", task_id="T", role=RoleSpec(name="r", writable=["*"]), prompt="", fake_script=[])

    run_once(spec, worktree, run_dir, image="x", containers=containers)

    for mount in containers.specs[0].mounts:
        source = mount.source.resolve()
        assert source.is_relative_to(worktree.resolve()) or source.is_relative_to(run_dir.parent.resolve()), source


def test_input_folder_is_removed_after_the_run(tmp_path: Path) -> None:
    worktree = tmp_path / "wt"
    worktree.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=worktree, check=True)
    run_dir = tmp_path / "runs" / "A-2"
    spec = RunSpec(run_id="A-2", task_id="T", role=RoleSpec(name="r", writable=["*"]), prompt="", fake_script=[])
    run_once(spec, worktree, run_dir, image="x", containers=Recorder())
    assert sorted(p.name for p in run_dir.parent.iterdir()) == ["A-2"]
