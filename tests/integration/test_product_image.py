"""プロダクトのイメージ（基本設計書 9.1 節）：baton の土台のイメージの上に、プロダクトの道具を足す。"""

from pathlib import Path

from baton.adapters.images import build_product_image
from baton.runner.single_run import run_check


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
