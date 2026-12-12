"""通信を絞るプロキシのコンテナと、役のコンテナが入る内側のネットワーク（#145）。Docker（Mac では Colima）。

- 内側のネットワーク（NETWORK）は internal。入ったコンテナは外へ直接出られない
- プロキシ（NAME）は、外へ出られるネットワーク（OUTSIDE、Collector と同じもの）と内側の両方に入る。
  内側では名前 egress で届く。Mac の側にはポートを開かない
- Collector が動いていれば、内側のネットワークにもつなぐ（役のコンテナから名前 collector で届くように）

プロキシは、エージェントの土台のイメージで buildia.agent.egress を動かす。決まりは core/egress.py。
"""

from collections.abc import Iterable

import docker
import docker.errors
from docker.models.containers import Container
from docker.models.networks import Network

from buildia.adapters import collector
from buildia.adapters.containers import DockerContainers
from buildia.core import egress as rules

NAME = "buildia-egress"
OLD_NAMES = ("application-creator-egress",)  # 前の名前（ADR 0061）。残ると古いイメージをつかんだままになる
NETWORK = "buildia-agents"
OUTSIDE = collector.NETWORK
MEMORY = "64m"  # 8GB の Mac のため小さく（Python の asyncio だけ）
ENTRYPOINT = ["python", "-m", "buildia.agent.egress"]


def _client(client: docker.DockerClient | None) -> docker.DockerClient:
    return client or DockerContainers().client


def _existing(client: docker.DockerClient, name: str) -> Container | None:
    try:
        return client.containers.get(name)
    except docker.errors.NotFound:
        return None


def _named(client: docker.DockerClient, name: str) -> list[Network]:
    # Docker の名前の絞り込みは前方一致もするので、ちょうど同じ名前だけを残す
    return [n for n in client.networks.list(names=[name]) if n.name == name]


def _ensure_network(client: docker.DockerClient, name: str, *, internal: bool) -> None:
    found = _named(client, name)
    if not found:
        if internal:
            client.networks.create(name, driver="bridge", internal=True)
        else:
            client.networks.create(name, driver="bridge")
        return
    if internal and not found[0].attrs.get("Internal"):
        # 同じ名前で外へ出られるネットワークがあると、役のコンテナが外へ直接出られてしまう。動かさない
        raise RuntimeError(f"ネットワーク {name} が internal ではない。docker network rm {name} で消してから起こし直す")


def _networks_of(container: Container) -> set[str]:
    return set((container.attrs.get("NetworkSettings") or {}).get("Networks") or {})


def _same(current: Container, image: str, allow: str, network: str) -> bool:
    config = current.attrs.get("Config") or {}
    env = dict(item.split("=", 1) for item in config.get("Env") or [] if "=" in item)
    return (
        current.status == "running"
        and config.get("Image") == image
        and env.get(rules.ALLOW_ENV, "") == allow
        and network in _networks_of(current)
    )


def ensure(
    image: str,
    *,
    client: docker.DockerClient | None = None,
    extra_hosts: Iterable[str] = (),
    name: str = NAME,
    network: str = NETWORK,
) -> str:
    """プロキシを起こす（同じイメージと同じ名前の一覧で動いていれば、そのまま）。役のコンテナが入るネットワークを返す。"""
    docker_client = _client(client)
    _ensure_network(docker_client, network, internal=True)
    _ensure_network(docker_client, OUTSIDE, internal=False)
    allow = ",".join(extra_hosts)
    if name == NAME:
        collector.remove_old(docker_client, OLD_NAMES)
    current = _existing(docker_client, name)
    if current is None or not _same(current, image, allow, network):
        if current is not None:
            current.remove(force=True)
        proxy = docker_client.containers.run(  # type: ignore[call-overload]  # docker の型の restart_policy が狭い
            image,
            name=name,
            detach=True,
            entrypoint=ENTRYPOINT,
            user="agent",
            environment={rules.ALLOW_ENV: allow},
            network=OUTSIDE,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges"],
            read_only=True,
            mem_limit=MEMORY,
            restart_policy={"Name": "unless-stopped"},
            labels={"buildia.role": "egress"},
        )
        docker_client.networks.get(network).connect(proxy, aliases=[rules.ALIAS])
    if name == NAME:
        _connect_collector(docker_client, network)
    return network


def _connect_collector(client: docker.DockerClient, network: str) -> None:
    current = _existing(client, collector.NAME)
    if current is not None and network not in _networks_of(current):
        client.networks.get(network).connect(current, aliases=[collector.ALIAS])


def stop(*, client: docker.DockerClient | None = None, name: str = NAME, network: str | None = None) -> None:
    """プロキシを止めて消す。network を渡せば、そのネットワークも消す（試しで作ったもの）。"""
    docker_client = _client(client)
    current = _existing(docker_client, name)
    if current is not None:
        current.remove(force=True)
    if network is not None:
        for found in _named(docker_client, network):
            found.remove()
