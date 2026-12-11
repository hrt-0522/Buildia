"""エージェントのイメージは、コードの版に合わせる（古いイメージを使って、指示の形が合わなくなるのを防ぐ）。

Mac での M3 の確かめで、M1 のときに作った application-creator-agent:dev を使い続け、
新しいランナーの指示（from_attempt・aws）を古い起動プログラムが受け付けずに止まった。
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from application_creator.adapters import images


@pytest.fixture
def root(tmp_path: Path) -> Path:
    real = images.ROOT
    copy = tmp_path / "application_creator"
    for rel in ("src/application_creator", "images/agent"):
        shutil.copytree(real / rel, copy / rel, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(real / "uv.lock", copy / "uv.lock")
    return copy


def test_tag_changes_when_the_code_changes(root: Path) -> None:
    before = images.agent_image_tag(install_sdk=True, install_emulator=True, root=root)
    assert before.startswith("application-creator-agent:")
    (root / "src/application_creator/core/models.py").write_text("# 変えた\n", encoding="utf-8")
    assert images.agent_image_tag(install_sdk=True, install_emulator=True, root=root) != before


def test_tag_changes_with_what_is_installed(root: Path) -> None:
    tags = {
        images.agent_image_tag(install_sdk=sdk, install_emulator=emu, root=root)
        for sdk in (True, False)
        for emu in (True, False)
    }
    assert len(tags) == 4


def test_pycache_does_not_change_the_tag(root: Path) -> None:
    before = images.agent_image_tag(install_sdk=False, install_emulator=False, root=root)
    (root / "src/application_creator/__pycache__").mkdir()
    (root / "src/application_creator/__pycache__/x.pyc").write_bytes(b"\0")
    assert images.agent_image_tag(install_sdk=False, install_emulator=False, root=root) == before


def test_ensure_builds_only_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[str] = []
    present: set[str] = set()

    def fake_inspect(args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 0 if args[-1] in present else 1, "", "")

    def fake_build(tag: str, install_sdk: bool = True, install_emulator: bool = True) -> None:
        built.append(tag)
        present.add(tag)

    monkeypatch.setattr(subprocess, "run", fake_inspect)
    monkeypatch.setattr(images, "build_agent_image", fake_build)
    first = images.ensure_agent_image(install_sdk=False, install_emulator=False)
    second = images.ensure_agent_image(install_sdk=False, install_emulator=False)
    assert first == second
    assert built == [first]


def test_old_application_creator_images_are_the_ones_to_remove() -> None:
    """M5 の 5 回目の Mac の確かめで、Mac のディスクがいっぱいになった。コードが変わるたびにエージェントの
    イメージを作り、試すたびにプロダクトのイメージを作るのに、古いものを消していなかった。"""

    names = [
        "application-creator-agent:aaaa",
        "application-creator-agent:bbbb",
        "application-creator-product:cccc",
        "baton-agent:eeee",  # 名前を変える前（Baton のころ）のもの
        "baton-product-repo:dddd",  # 前の版の名前（M4 まで）
        "baton-spike-01:latest",  # M0 のスパイク
        "python:3.12-slim",  # Application Creator のものではないので、触らない
        "someone/application-creator-agent:x",
        "<none>:<none>",
    ]
    assert images.stale_application_creator_images(names, keep={"application-creator-agent:bbbb"}) == [
        "application-creator-agent:aaaa",
        "application-creator-product:cccc",
        "baton-agent:eeee",
        "baton-product-repo:dddd",
        "baton-spike-01:latest",
    ]


def test_pruning_also_drops_old_build_cache_and_returns_space_to_the_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    """2026-12-11：main を新しくして役のイメージを作り直すたびにビルドのキャッシュがたまり、Colima の VM が
    5GB → 11GB にふくらんで Mac の空きが 9GB を切った（手で消したら 5.8GB 空いた）。

    古いイメージと一緒に、しばらく使っていないビルドのキャッシュも消し、空いた分を Mac に返す（fstrim）。
    今作ったばかりのキャッシュは残す（次の作り直しを速くするため）。
    """
    calls: list[list[str]] = []

    def fake_run(args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(list(args))
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    images.prune_application_creator_images(keep=set())
    builder = [c for c in calls if c[:3] == ["docker", "builder", "prune"]]
    assert len(builder) == 1
    assert any(a.startswith("-") and "f" in a and not a.startswith("--") for a in builder[0])  # 聞き返さない
    assert any(a.startswith("until=") for a in builder[0])  # 今作ったキャッシュは残す
    assert ["colima", "ssh", "--", "sudo", "fstrim", "-a"] in calls
