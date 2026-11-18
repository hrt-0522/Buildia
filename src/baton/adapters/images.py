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


def agent_image_tag(install_sdk: bool, install_emulator: bool, root: Path = ROOT) -> str:
    """コードの版に合ったイメージの名前。src/baton・Dockerfile・uv.lock・入れるもののハッシュ。"""
    h = hashlib.sha256(f"sdk={install_sdk} emulator={install_emulator}\n".encode())
    files = [root / "uv.lock", root / "images" / "agent" / "Dockerfile"]
    files += sorted(p for p in (root / "src" / "baton").rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    for path in files:
        h.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return f"baton-agent:{h.hexdigest()[:12]}"


def ensure_agent_image(install_sdk: bool = True, install_emulator: bool = True) -> str:
    """コードの版に合ったイメージを返す。無ければ作る（あれば作り直さない）。"""
    tag = agent_image_tag(install_sdk, install_emulator)
    found = subprocess.run(["docker", "image", "inspect", tag], capture_output=True, check=False)
    if found.returncode != 0:
        build_agent_image(tag, install_sdk=install_sdk, install_emulator=install_emulator)
    return tag


def stale_baton_images(names: list[str], keep: set[str]) -> list[str]:
    """baton が作ったイメージ（名前が baton- で始まるもの）のうち、keep に無いもの。ほかのイメージには触らない。

    前の版の名前（baton-product-repo、M0 のスパイクの baton-spike-*）も、baton が作ったものとして消す。
    """
    return [n for n in names if "/" not in n and n.startswith("baton-") and n not in keep]


def prune_baton_images(keep: set[str]) -> list[str]:
    """baton が作った古いイメージと、使われていない作りかけの層を消す。消したイメージの名前を返す。

    コードが変わるたびにエージェントのイメージを、試すたびにプロダクトのイメージを作るので、消さないと
    Colima の VM のディスクがふくらみ続ける（M5 の Mac の確かめで、Mac のディスクがいっぱいになった）。
    プロダクトのイメージは、必要になったときに作り直す（層は残っていれば速い）。使っているものは消せないので飛ばす。
    """
    listed = subprocess.run(
        ["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"], capture_output=True, text=True, check=True
    )
    removed = []
    for name in stale_baton_images(listed.stdout.split(), keep):
        if subprocess.run(["docker", "rmi", name], capture_output=True, check=False).returncode == 0:
            removed.append(name)
    subprocess.run(["docker", "image", "prune", "-f"], capture_output=True, check=False)  # 名前の無い古い層
    return removed


def build_product_image(repo: Path, base: str) -> str:
    """プロダクトの .baton/Dockerfile（ARG BASE、FROM ${BASE}）でイメージを作り、その名前を返す。無ければ base を使う。

    名前には Dockerfile と base の中身のハッシュを入れる（変わらなければ作り直しは速い）。
    """
    dockerfile = repo / ".baton" / "Dockerfile"
    if not dockerfile.exists():
        return base
    digest = hashlib.sha256(dockerfile.read_bytes() + base.encode()).hexdigest()[:12]
    tag = f"baton-product:{digest}"  # 作業ツリーごとに呼ぶので、名前ではなく中身で決める
    build = ["docker", "build", "--quiet", "--file", str(dockerfile), "--build-arg", f"BASE={base}"]
    if ca := os.environ.get("BATON_EXTRA_CA_CERT"):
        build += ["--secret", f"id=extra_ca,src={ca}"]
    subprocess.run([*build, "--tag", tag, str(dockerfile.parent)], check=True, stdout=subprocess.DEVNULL)
    return tag
