"""エージェントの土台のイメージを作る（基本設計書 9.1 節）。

依存の版は uv.lock から書き出して入れる（手元とコンテナで版がずれないように）。
"""

import hashlib
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DOCKERFILE = ROOT / "images" / "agent" / "Dockerfile"


def build_agent_image(tag: str, install_sdk: bool = True, install_emulator: bool = True) -> None:
    """install_sdk=False は作り物の役だけを動かす軽いイメージ（Agent SDK を入れない）。

    install_emulator=False は AWS Emulator を入れない（AWS を使わないテストを速くするため）。
    """
    with tempfile.TemporaryDirectory() as reqs:
        export = ["uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--no-hashes", "--quiet"]
        if install_sdk:
            export += ["--extra", "agent"]
        export += ["--output-file", str(Path(reqs) / "requirements.txt")]
        subprocess.run(export, cwd=ROOT, check=True)
        build = ["docker", "build", "--quiet", "--file", str(DOCKERFILE), "--build-context", f"reqs={reqs}"]
        build += ["--build-arg", f"INSTALL_EMULATOR={1 if install_emulator else 0}"]
        if ca := os.environ.get("BATON_EXTRA_CA_CERT"):
            build += ["--secret", f"id=extra_ca,src={ca}"]
        subprocess.run([*build, "--tag", tag, str(ROOT)], check=True, stdout=subprocess.DEVNULL)


def build_product_image(repo: Path, base: str) -> str:
    """プロダクトの .baton/Dockerfile（ARG BASE、FROM ${BASE}）でイメージを作り、その名前を返す。無ければ base を使う。

    名前には Dockerfile と base の中身のハッシュを入れる（変わらなければ作り直しは速い）。
    """
    dockerfile = repo / ".baton" / "Dockerfile"
    if not dockerfile.exists():
        return base
    digest = hashlib.sha256(dockerfile.read_bytes() + base.encode()).hexdigest()[:12]
    tag = f"baton-product-{repo.name.lower()}:{digest}"
    build = ["docker", "build", "--quiet", "--file", str(dockerfile), "--build-arg", f"BASE={base}"]
    if ca := os.environ.get("BATON_EXTRA_CA_CERT"):
        build += ["--secret", f"id=extra_ca,src={ca}"]
    subprocess.run([*build, "--tag", tag, str(dockerfile.parent)], check=True, stdout=subprocess.DEVNULL)
    return tag
