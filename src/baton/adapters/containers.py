"""エージェントのコンテナを起こして、終わるまで待ち、必ず破棄する（Docker の API。Mac では Colima）。"""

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


@dataclass(frozen=True)
class ContainerOutcome:
    exit_code: int | None
    logs: str
    timed_out: bool


class DockerContainers:
    def __init__(self, client: docker.DockerClient | None = None) -> None:
        self.client = client or docker.from_env()

    def run(self, spec: ContainerSpec, timeout_s: float) -> ContainerOutcome:
        container = self.client.containers.create(
            spec.image,
            environment=spec.env,
            mounts=[DockerMount(m.target, str(m.source), type="bind", read_only=m.read_only) for m in spec.mounts],
            network_disabled=not spec.network,
            mem_limit=spec.memory,
            labels=spec.labels,
            user=spec.user,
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
