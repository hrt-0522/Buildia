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
        if ca := os.environ.get("APPLICATION_CREATOR_EXTRA_CA_CERT"):
            build += ["--secret", f"id=extra_ca,src={ca}"]
        subprocess.run([*build, "--tag", tag, str(ROOT)], check=True, stdout=subprocess.DEVNULL)


def agent_image_tag(install_sdk: bool, install_emulator: bool, root: Path = ROOT) -> str:
    """コードの版に合ったイメージの名前。src/application_creator・Dockerfile・uv.lock・入れるもののハッシュ。"""
    h = hashlib.sha256(f"sdk={install_sdk} emulator={install_emulator}\n".encode())
    files = [root / "uv.lock", root / "images" / "agent" / "Dockerfile"]
    files += sorted(
        p for p in (root / "src" / "application_creator").rglob("*") if p.is_file() and "__pycache__" not in p.parts
    )
    for path in files:
        h.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return f"application-creator-agent:{h.hexdigest()[:12]}"


def ensure_agent_image(install_sdk: bool = True, install_emulator: bool = True) -> str:
    """コードの版に合ったイメージを返す。無ければ作る（あれば作り直さない）。"""
    tag = agent_image_tag(install_sdk, install_emulator)
    found = subprocess.run(["docker", "image", "inspect", tag], capture_output=True, check=False)
    if found.returncode != 0:
        build_agent_image(tag, install_sdk=install_sdk, install_emulator=install_emulator)
    return tag


def stale_application_creator_images(names: list[str], keep: set[str]) -> list[str]:
    """Application Creator が作ったイメージ（名前が application-creator- で始まるもの）のうち、keep に無いもの。

    ほかのイメージには触らない。

    名前を変える前（Baton のころ）の baton-* も、Application Creator が作ったものとして消す。
    """
    return [n for n in names if "/" not in n and n.startswith(("application-creator-", "baton-")) and n not in keep]


def prune_application_creator_images(keep: set[str]) -> list[str]:
    """Application Creator が作った古いイメージと、使われていない作りかけの層を消す。消したイメージの名前を返す。

    コードが変わるたびにエージェントのイメージを、試すたびにプロダクトのイメージを作るので、消さないと
    Colima の VM のディスクがふくらみ続ける（M5 の Mac の確かめで、Mac のディスクがいっぱいになった）。
    プロダクトのイメージは、必要になったときに作り直す（層は残っていれば速い）。使っているものは消せないので飛ばす。
    """
    listed = subprocess.run(
        ["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"], capture_output=True, text=True, check=True
    )
    removed = []
    for name in stale_application_creator_images(listed.stdout.split(), keep):
        if subprocess.run(["docker", "rmi", name], capture_output=True, check=False).returncode == 0:
            removed.append(name)
    subprocess.run(["docker", "image", "prune", "-f"], capture_output=True, check=False)  # 名前の無い古い層
    # しばらく使っていないビルドのキャッシュ。今作ったばかりのものは残す（次の作り直しを速くする）
    subprocess.run(
        ["docker", "builder", "prune", "-af", "--filter", f"until={BUILD_CACHE_KEEP}"], capture_output=True, check=False
    )
    _return_space_to_the_mac()
    return removed


# ビルドのキャッシュを残す長さ。役のイメージを作り直すたびに数 GB たまる（2026-12-11 の Mac で 5.8GB）
BUILD_CACHE_KEEP = "24h"


def _return_space_to_the_mac() -> None:
    """Colima の VM の中で空いた分を、Mac のディスクに返す（fstrim）。Colima が無ければ何もしない。"""
    try:
        subprocess.run(["colima", "ssh", "--", "sudo", "fstrim", "-a"], capture_output=True, check=False, timeout=120)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return


def build_product_image(repo: Path, base: str) -> str:
    """プロダクトの .baton/Dockerfile（ARG BASE、FROM ${BASE}）でイメージを作り、その名前を返す。無ければ base を使う。

    名前には Dockerfile と base の中身のハッシュを入れる（変わらなければ作り直しは速い）。
    """
    dockerfile = repo / ".baton" / "Dockerfile"
    if not dockerfile.exists():
        return base
    digest = hashlib.sha256(dockerfile.read_bytes() + base.encode()).hexdigest()[:12]
    tag = f"application-creator-product:{digest}"  # 作業ツリーごとに呼ぶので、名前ではなく中身で決める
    build = ["docker", "build", "--quiet", "--file", str(dockerfile), "--build-arg", f"BASE={base}"]
    if ca := os.environ.get("APPLICATION_CREATOR_EXTRA_CA_CERT"):
        build += ["--secret", f"id=extra_ca,src={ca}"]
    subprocess.run([*build, "--tag", tag, str(dockerfile.parent)], check=True, stdout=subprocess.DEVNULL)
    return tag
