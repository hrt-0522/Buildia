"""エージェントのコンテナを起こして、終わるまで待ち、必ず破棄する（Docker の API。Mac では Colima）。"""

import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import docker
from docker.types import Mount as DockerMount
from requests.exceptions import ConnectionError as RequestsConnectionError
from requests.exceptions import ReadTimeout


@dataclass(frozen=True)
class Mount:
    source: Path
    target: str
    read_only: bool


@dataclass(frozen=True)
class ContainerSpec:
    image: str
    mounts: list[Mount]
    env: dict[str, str]
    network: bool
    labels: dict[str, str] = field(default_factory=dict)
    memory: str = "1536m"
    user: str = "agent"
    entrypoint: list[str] | None = None
    network_name: str | None = (
        None  # 入れる Docker のネットワーク（Collector に届くように）。network が True のときだけ
    )


@dataclass(frozen=True)
class ContainerOutcome:
    exit_code: int | None
    logs: str
    timed_out: bool


def vm_available_mb(image: str) -> float | None:
    """Docker が動く VM（Mac では Colima）の空きメモリ（MemAvailable）。

    /proc/meminfo は、コンテナの中でも VM のものが見える。
    """
    try:
        out = DockerContainers().client.containers.run(
            image, entrypoint=["cat", "/proc/meminfo"], remove=True, network_disabled=True, user="agent"
        )
    except docker.errors.DockerException:
        return None
    for line in out.decode("utf-8", errors="replace").splitlines():
        if line.startswith("MemAvailable:"):
            return round(int(line.split()[1]) / 1024, 1)
    return None


MIN_FREE_DISK_MB = 4096


def vm_free_disk_mb(image: str) -> float | None:
    """Docker が動く VM（Mac では Colima）のディスクの空き。コンテナの / は VM のディスクの上にある。"""
    try:
        out = DockerContainers().client.containers.run(
            image, entrypoint=["df", "-Pm", "/"], remove=True, network_disabled=True, user="agent"
        )
    except docker.errors.DockerException:
        return None
    lines = out.decode("utf-8", errors="replace").strip().splitlines()
    try:
        return float(lines[-1].split()[3])
    except (IndexError, ValueError):
        return None


def disk_problem(host_free_mb: float, vm_free_mb: float | None, need_mb: float = MIN_FREE_DISK_MB) -> str | None:
    """ディスクの空きが足りなければ、その知らせ（平易な言葉で）。足りれば None。VM の空きが分からなければ止めない。"""
    if host_free_mb < need_mb:
        return (
            f"Mac のディスクの空きが {host_free_mb:.0f} MB しかない（{need_mb:.0f} MB 要る）。"
            "空けてから動かす（Application Creator の古いイメージは、動き出すときに消す）"
        )
    if vm_free_mb is not None and vm_free_mb < need_mb:
        return (
            f"Docker の VM（Colima）のディスクの空きが {vm_free_mb:.0f} MB しかない（{need_mb:.0f} MB 要る）。"
            "docker system df で使っているものを確かめる"
        )
    return None


@dataclass(frozen=True)
class DiskReading:
    """ディスクの空きを 1 回測ったもの。待つかどうか（problem）と、観測に送る値（free_mb）の両方に使う。"""

    host_free_mb: float  # Mac（ホーム）
    vm_free_mb: float | None  # Docker の VM（Colima）。測れなければ None

    def problem(self, need_mb: float = MIN_FREE_DISK_MB) -> str | None:
        return disk_problem(self.host_free_mb, self.vm_free_mb, need_mb)

    def free_mb(self) -> dict[str, float]:
        """場所（host・vm）ごとの空き。測れなかった場所は入れない。"""
        out = {"host": self.host_free_mb}
        if self.vm_free_mb is not None:
            out["vm"] = self.vm_free_mb
        return out


def docker_host() -> str | None:
    """Docker の接続先。DOCKER_HOST があればそれ、なければ docker の今の context（Colima はここに持つ）。

    Python の docker ライブラリは context を読まないので、docker コマンドに聞く。
    どちらも無ければ None（ライブラリの既定）。
    """
    if host := os.environ.get("DOCKER_HOST"):
        return host
    try:
        done = subprocess.run(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    host = done.stdout.strip()
    return host if done.returncode == 0 and host else None


class DockerContainers:
    def __init__(self, client: docker.DockerClient | None = None) -> None:
        if client is None:
            host = docker_host()
            client = docker.DockerClient(base_url=host) if host else docker.from_env()
        self.client = client

    def remove_labeled(self, key: str, values: list[str]) -> None:
        """ラベルが合うコンテナを止めて消す（落ちたランナーが残したもの）。"""
        for value in values:
            for container in self.client.containers.list(all=True, filters={"label": f"{key}={value}"}):
                container.remove(force=True)

    def run(self, spec: ContainerSpec, timeout_s: float) -> ContainerOutcome:
        container = self.client.containers.create(
            spec.image,
            environment=spec.env,
            mounts=[DockerMount(m.target, str(m.source), type="bind", read_only=m.read_only) for m in spec.mounts],
            network_disabled=not spec.network,
            network=spec.network_name if spec.network else None,
            mem_limit=spec.memory,
            labels=spec.labels,
            user=spec.user,
            entrypoint=spec.entrypoint,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges"],
        )
        timed_out = False
        exit_code: int | None = None
        try:
            container.start()
            try:
                exit_code = int(container.wait(timeout=timeout_s)["StatusCode"])
            except (ReadTimeout, RequestsConnectionError):
                timed_out = True
                container.kill()
            logs = container.logs().decode("utf-8", errors="replace")
        finally:
            container.remove(force=True)
        return ContainerOutcome(exit_code=exit_code, logs=logs, timed_out=timed_out)
