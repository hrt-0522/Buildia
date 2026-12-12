"""OpenTelemetry Collector を Docker（Mac では Colima）で常駐させる（docs/observability.md、#113）。

受け口は Mac の中（127.0.0.1）にだけ開く。役のコンテナは、同じネットワークに入れて名前（collector）で届く。
記録は <root>/telemetry/{traces,metrics,logs}.jsonl（OTLP の JSON Lines）。Colima がコンテナに見せるのは
ホームの下だけなので、root はホームの下に置く。
"""

import time
import urllib.error
import urllib.request
from pathlib import Path

import docker
import docker.errors
from docker.models.containers import Container

from buildia.adapters.containers import DockerContainers
from buildia.core.feature import collector_template

# 版をダイジェストで固定する（タグは書き換えられることがあるため）。上げるときは両方を変える
IMAGE = (
    "otel/opentelemetry-collector-contrib:0.166.0"
    "@sha256:3e18fe04181de50bdd72e23ad4a4d6214b54351e63d496f1c58127cc4541ad7f"
)
NAME = "buildia-collector"
OLD_NAMES = ("application-creator-collector",)  # 前の名前（ADR 0061）。残ると Mac の側の受け口を取り合う
NETWORK = "buildia"
ALIAS = "collector"
MOUNT = "/telemetry"
CONFIG_TARGET = "/etc/otelcol-contrib/config.yaml"
MEMORY = "256m"  # 8GB の Mac のため小さく。設定の memory_limiter（200MiB）より上にする
PORT = 4318  # コンテナの中の受け口（役のコンテナはここに送る）
# Mac の側の受け口。OTLP の標準の 4318 は、ほかの道具の Collector が使っていることがある（#139 で衝突した）
HOST_PORT = 14318
AGENT_ENDPOINT = f"http://{ALIAS}:{PORT}"


def config_text() -> str:
    """設定はプロダクトの土台と同じもの（core/collector.yaml。土台役が .baton/collector.yaml に写す）。"""
    return collector_template()


def _client(client: docker.DockerClient | None) -> docker.DockerClient:
    return client or DockerContainers().client


def _ensure_network(client: docker.DockerClient) -> None:
    if not client.networks.list(names=[NETWORK]):
        client.networks.create(NETWORK, driver="bridge")


def _existing(client: docker.DockerClient, name: str) -> Container | None:
    try:
        return client.containers.get(name)
    except docker.errors.NotFound:
        return None


def remove_old(client: docker.DockerClient, names: tuple[str, ...]) -> None:
    """前の名前で起こしたコンテナを消す（名前を変えたあと、受け口やイメージをつかんだまま残らないように）。"""
    for old in names:
        found = _existing(client, old)
        if found is not None:
            found.remove(force=True)


def _host_port(container: Container) -> int | None:
    bindings = (container.attrs.get("HostConfig") or {}).get("PortBindings") or {}
    for binding in bindings.get(f"{PORT}/tcp") or []:
        try:
            return int(binding["HostPort"])
        except (KeyError, TypeError, ValueError):
            return None
    return None


def ensure(root: Path, *, client: docker.DockerClient | None = None, port: int = HOST_PORT, name: str = NAME) -> str:
    """Collector を起こす（同じイメージで動いていれば、そのまま）。ランナーとサーバーの送り先を返す。"""
    docker_client = _client(client)
    _ensure_network(docker_client)
    folder = root / "telemetry"
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o777)  # Collector はコンテナの中のふつうのユーザーで書く
    config = folder / "collector.yaml"
    config.write_text(config_text(), encoding="utf-8")
    if name == NAME:
        remove_old(docker_client, OLD_NAMES)
    current = _existing(docker_client, name)
    if (
        current is not None
        and current.status == "running"
        and current.attrs["Config"]["Image"] == IMAGE
        and _host_port(current) == port
    ):
        return f"http://127.0.0.1:{port}"
    if current is not None:
        current.remove(force=True)
    docker_client.containers.run(  # type: ignore[call-overload]  # docker の型の networking_config が狭い
        IMAGE,
        name=name,
        detach=True,
        network=NETWORK,
        ports={f"{PORT}/tcp": ("127.0.0.1", port)},
        mounts=[
            docker.types.Mount(MOUNT, str(folder), type="bind"),
            docker.types.Mount(CONFIG_TARGET, str(config), type="bind", read_only=True),
        ],
        mem_limit=MEMORY,
        restart_policy={"Name": "unless-stopped"},
        labels={"buildia.role": "collector"},
        # 役のコンテナは名前（collector）で届く。試しに起こす別の名前のものには付けない（名前がぶつかるため）
        networking_config={NETWORK: docker_client.api.create_endpoint_config(aliases=[ALIAS] if name == NAME else [])},
    )
    return f"http://127.0.0.1:{port}"


def wait_ready(endpoint: str, timeout_s: float = 60.0) -> None:
    """受け口が開くまで待つ（中身の無い OTLP を送って、2xx が返れば開いている）。

    2xx でない返事は、ほかのものがそのポートにいるということ（#139）。待たずに止める。
    """
    if not endpoint.startswith("http://127.0.0.1:"):
        raise ValueError(f"Collector の受け口は Mac の中だけ（{endpoint}）")
    deadline = time.time() + timeout_s
    while True:
        try:
            request = urllib.request.Request(  # noqa: S310 - 上で http://127.0.0.1 だけに絞った
                f"{endpoint}/v1/traces", data=b"{}", headers={"Content-Type": "application/json"}, method="POST"
            )
            with urllib.request.urlopen(request, timeout=2):  # noqa: S310 - 同じ
                return
        except urllib.error.HTTPError as error:
            raise RuntimeError(
                f"{endpoint} にいるのは Buildia の Collector ではない（/v1/traces が {error.code}）"
            ) from error
        except OSError:
            if time.time() > deadline:
                raise
            time.sleep(0.5)


def stop(*, client: docker.DockerClient | None = None, name: str = NAME) -> None:
    current = _existing(_client(client), name)
    if current is not None:
        current.remove(force=True)
