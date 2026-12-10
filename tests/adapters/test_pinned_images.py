"""役のイメージの材料は版を固定する（#146、セキュリティ設計書 T9）。作り直すたびに中身が変わらないように。"""

import re
from pathlib import Path

import yaml

from application_creator.adapters import images

DOCKERFILE = images.DOCKERFILE.read_text(encoding="utf-8")
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}\b")


def test_base_image_is_pinned_by_digest() -> None:
    froms = [line for line in DOCKERFILE.splitlines() if line.startswith("FROM ")]
    assert froms
    for line in froms:
        assert DIGEST.search(line), line


def test_aws_emulator_is_pinned_and_checked() -> None:
    assert "/latest/" not in DOCKERFILE
    assert re.search(r"^ARG AWS_EMULATOR_VERSION=\d", DOCKERFILE, re.M)
    for arch in ("amd64", "arm64"):
        assert re.search(rf"^ARG AWS_EMULATOR_SHA256_{arch.upper()}=[0-9a-f]{{64}}$", DOCKERFILE, re.M)
    assert "sha256sum -c" in DOCKERFILE


def test_dependabot_updates_the_base_image() -> None:
    config = yaml.safe_load((Path(images.ROOT) / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    docker = [u for u in config["updates"] if u["package-ecosystem"] == "docker"]
    assert [u["directory"] for u in docker] == ["/images/agent"]
    assert docker[0]["cooldown"]["default-days"] >= 7
