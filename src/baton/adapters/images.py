"""エージェントの土台のイメージを作る（基本設計書 9.1 節）。

依存の版は uv.lock から書き出して入れる（手元とコンテナで版がずれないように）。
"""

import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DOCKERFILE = ROOT / "images" / "agent" / "Dockerfile"


def build_agent_image(tag: str, install_sdk: bool = True) -> None:
    """install_sdk=False は作り物の役だけを動かす軽いイメージ（Agent SDK を入れない）。"""
    with tempfile.TemporaryDirectory() as reqs:
        export = ["uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--no-hashes", "--quiet"]
        if install_sdk:
            export += ["--extra", "agent"]
        export += ["--output-file", str(Path(reqs) / "requirements.txt")]
        subprocess.run(export, cwd=ROOT, check=True)
        build = ["docker", "build", "--quiet", "--file", str(DOCKERFILE), "--build-context", f"reqs={reqs}"]
        if ca := os.environ.get("BATON_EXTRA_CA_CERT"):
            build += ["--secret", f"id=extra_ca,src={ca}"]
        subprocess.run([*build, "--tag", tag, str(ROOT)], check=True, stdout=subprocess.DEVNULL)
