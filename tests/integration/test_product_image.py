"""プロダクトのイメージ（基本設計書 9.1 節）：Application Creator の土台のイメージの上に、プロダクトの道具を足す。"""

import subprocess
from pathlib import Path

from application_creator.adapters.containers import vm_free_disk_mb
from application_creator.adapters.images import build_product_image, prune_application_creator_images
from application_creator.runner.single_run import run_check


def test_product_tools_are_added_on_top_of_the_agent_image(agent_image: str, tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / ".baton").mkdir(parents=True)
    (repo / ".baton" / "Dockerfile").write_text(
        "ARG BASE\nFROM ${BASE}\nUSER root\nRUN echo 道具 > /opt/product-tool\nUSER agent\n", encoding="utf-8"
    )
    image = build_product_image(repo, base=agent_image)
    assert image != agent_image
    code, log = run_check("A-img", "cat /opt/product-tool && id -un", repo, tmp_path / "run", image=image)
    assert code == 0
    assert log.split() == ["道具", "agent"]  # 道具が入り、ふつうのユーザーのまま


def test_without_a_dockerfile_the_agent_image_is_used(agent_image: str, tmp_path: Path) -> None:
    assert build_product_image(tmp_path, base=agent_image) == agent_image


def test_a_writable_check_can_fix_files_and_a_gate_cannot(agent_image: str, worktree: Path, tmp_path: Path) -> None:
    """書式を整えるコマンドは作業ツリーを書ける。テストのゲートは書けない（読み取り専用のまま）。"""
    fix = "sed -i 's/a + b/a+b/' src/app.py"
    code, _ = run_check("A-gate", fix, worktree, tmp_path / "gate", image=agent_image)
    assert code != 0
    assert "a + b" in (worktree / "src/app.py").read_text()
    code, log = run_check("A-fmt", fix, worktree, tmp_path / "fmt", image=agent_image, writable=True)
    assert code == 0, log
    assert "a+b" in (worktree / "src/app.py").read_text()


def test_old_application_creator_images_are_removed_and_the_current_one_is_kept(agent_image: str) -> None:
    subprocess.run(["docker", "tag", agent_image, "application-creator-agent:old000000000"], check=True)
    removed = prune_application_creator_images(keep={agent_image})
    assert "application-creator-agent:old000000000" in removed
    names = subprocess.run(
        ["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"], capture_output=True, text=True, check=True
    ).stdout.split()
    assert agent_image in names
    assert "application-creator-agent:old000000000" not in names


def test_the_vm_free_disk_can_be_measured(agent_image: str) -> None:
    free = vm_free_disk_mb(agent_image)
    assert free is not None
    assert free > 0
