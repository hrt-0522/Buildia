"""手元の配達先（M23 #252、基本設計書 11.10、ADR 0067）：Docker（Mac では Colima）と Caddy 1 つ。

- アプリはコンテナ 1 つずつ。専用のネットワーク（`buildia-apps`）に入れ、柵（メモリ・CPU）をかけ、root では
  動かさないイメージ（型の配達の Dockerfile）を使う。秘密は渡さない。OTel は Buildia の Collector へ
- Caddy は Mac の中（127.0.0.1）にだけ開き、台帳から作った設定をまるごと読ませる（`core.delivery.caddy_config`）
- 台帳は `<root>/delivery/deployments.json`（鍵を持つので、持ち主だけが読める）

本物の配達の場所（別の機械・ドメイン・HTTPS）は、人に確かめてから別のつなぎで足す。
"""

import contextlib
import json
import secrets
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import docker
import docker.errors
from docker.models.containers import Container
from pydantic import ValidationError

from buildia.adapters import collector
from buildia.adapters.containers import DockerContainers
from buildia.core.delivery import (
    APP_NETWORK,
    CADDY_CONTAINER,
    Delivered,
    DeliveryError,
    Deployment,
    Ledger,
    Limits,
    Portal,
    app_container,
    caddy_config,
    deployment_name,
    placement_problems,
    portal_url,
    url,
)
from buildia.core.profiles import ProfileDeploy

# 版をダイジェストで固定する（タグは書き換えられることがあるため）。上げるときは両方を変える
CADDY_IMAGE = "caddy:2.10.2@sha256:c3d7ee5d2b11f9dc54f947f68a734c84e9c9666c92c88a7f30b9cba5da182adb"
CADDY_MEMORY = "64m"
CONFIG_DIR = "/etc/buildia"
CONFIG_FILE = "caddy.json"
LEDGER_FILE = "deployments.json"
HOST_PORT = 8780  # Mac の側の受け口（http://<名前>.apps.localhost:8780）
DOMAIN = "apps.localhost"
IMAGE_REPO = "buildia-app"
LABEL = "buildia.role"
SCOPE = "buildia.delivery.caddy"  # どの Caddy の配達か（試しで別の Caddy を起こしても、混ざらないように）


def ledger_path(root: Path) -> Path:
    return root / "delivery" / LEDGER_FILE


def read_ledger(root: Path) -> Ledger:
    """配達の台帳を読む（無ければ空）。サーバーも、これだけで読む（Docker に触らない）。"""
    path = ledger_path(root)
    if not path.exists():
        return Ledger()
    return Ledger.model_validate_json(path.read_text(encoding="utf-8"))


def save_ledger(root: Path, ledger: Ledger) -> None:
    """台帳を書く。鍵を持つので、持ち主だけが読める。"""
    path = ledger_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.touch(mode=0o600)
    tmp.chmod(0o600)
    tmp.write_text(ledger.model_dump_json(indent=2), encoding="utf-8")
    tmp.replace(path)


def _text(output: bytes | Iterator[bytes]) -> str:
    data = output if isinstance(output, bytes) else b"".join(output)
    return data.decode(errors="replace")


class DockerDelivery:
    def __init__(
        self,
        root: Path,
        *,
        client: docker.DockerClient | None = None,
        host_port: int = HOST_PORT,
        domain: str = DOMAIN,
        limits: Limits | None = None,
        caddy_name: str = CADDY_CONTAINER,
        network: str = APP_NETWORK,
    ) -> None:
        self.folder = root / "delivery"
        self.client = client or DockerContainers().client
        self.host_port = host_port
        self.domain = domain
        self.limits = limits or Limits()
        self.caddy_name = caddy_name
        self.network = network

    # 台帳

    def ledger(self) -> Ledger:
        return read_ledger(self.folder.parent)

    def _save(self, ledger: Ledger) -> None:
        save_ledger(self.folder.parent, ledger)

    def url_of(self, name: str) -> str:
        return url(name, self.domain, self.host_port)

    # Caddy

    def _existing(self, name: str) -> Container | None:
        try:
            return self.client.containers.get(name)
        except docker.errors.NotFound:
            return None

    def _ensure_network(self) -> None:
        if not self.client.networks.list(names=[self.network]):
            self.client.networks.create(self.network, driver="bridge")
        # アプリは名前（collector）で Collector に送る。Collector が動いていればこのネットワークにもつなぐ
        found = self._existing(collector.NAME)
        if found is not None:
            networks = (found.attrs.get("NetworkSettings") or {}).get("Networks") or {}
            if self.network not in networks:
                self.client.networks.get(self.network).connect(found, aliases=[collector.ALIAS])

    def _write_config(self, ledger: Ledger) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        config = self.folder / CONFIG_FILE
        tmp = config.with_suffix(".tmp")
        tmp.touch(mode=0o600)
        config_json = caddy_config(ledger.deployments, self.domain, portal=ledger.portal, port=self.host_port)
        tmp.write_text(json.dumps(config_json), encoding="utf-8")
        tmp.chmod(0o644)  # Caddy はコンテナの中の別のユーザーで読むことがある。フォルダは持ち主だけ
        tmp.replace(config)
        self.folder.chmod(0o711)

    def ensure_caddy(self) -> None:
        """Caddy を起こす（同じイメージと受け口で動いていれば、そのまま）。設定は今の台帳から作る。"""
        self._ensure_network()
        self._write_config(self.ledger())
        current = self._existing(self.caddy_name)
        if current is None or current.status != "running" or current.attrs["Config"]["Image"] != CADDY_IMAGE:
            if current is not None:
                current.remove(force=True)
            self._run_caddy()
        ledger = self.ledger()
        if ledger.portal is None:  # 入口のページの鍵（合鍵）を、初めの 1 回だけ作る
            token = secrets.token_urlsafe(24)
            ledger = ledger.model_copy(update={"portal": Portal(token=token, basic_hash=self._hash(token))})
            self._save(ledger)
            self._reload(ledger)

    def portal_url(self) -> str:
        return portal_url(self.domain, self.host_port)

    def _run_caddy(self) -> None:
        self.client.containers.run(  # type: ignore[call-overload]  # docker の型の restart_policy が狭い
            CADDY_IMAGE,
            ["caddy", "run", "--config", f"{CONFIG_DIR}/{CONFIG_FILE}"],
            name=self.caddy_name,
            detach=True,
            network=self.network,
            ports={"80/tcp": ("127.0.0.1", self.host_port)},
            mounts=[docker.types.Mount(CONFIG_DIR, str(self.folder), type="bind", read_only=True)],
            mem_limit=CADDY_MEMORY,
            restart_policy={"Name": "unless-stopped"},
            labels={LABEL: "delivery-caddy", SCOPE: self.caddy_name},
        )

    def _reload(self, ledger: Ledger) -> None:
        self._write_config(ledger)
        caddy = self._existing(self.caddy_name)
        if caddy is None:
            raise DeliveryError("Caddy が動いていない（ensure_caddy を先に）")
        code, output = caddy.exec_run(["caddy", "reload", "--config", f"{CONFIG_DIR}/{CONFIG_FILE}", "--force"])
        if code != 0:
            raise DeliveryError(f"Caddy が設定を読めない：{_text(output)[-2000:]}")

    def _hash(self, token: str) -> str:
        caddy = self._existing(self.caddy_name)
        if caddy is None:
            raise DeliveryError("Caddy が動いていない（ensure_caddy を先に）")
        code, output = caddy.exec_run(["caddy", "hash-password", "--plaintext", token])
        if code != 0:
            raise DeliveryError("鍵の bcrypt を作れない")
        return _text(output).strip()

    # 置く・消す

    def deliver(
        self, product: str, source: Path, deploy: ProfileDeploy, commit: str, pr: int | None = None
    ) -> Delivered:
        """source（作業ツリー）から配達のイメージを作り、置き換え、生きているかを確かめる。

        失敗は DeliveryError にまとめる（ランナーはそれだけを受けて、Issue に書く）。
        """
        try:
            return self._deliver(product, source, deploy, commit, pr)
        except (ValidationError, docker.errors.DockerException, OSError) as error:
            raise DeliveryError(f"{type(error).__name__}: {error}") from error

    def _deliver(self, product: str, source: Path, deploy: ProfileDeploy, commit: str, pr: int | None) -> Delivered:
        name = deployment_name(product, pr)
        self.ensure_caddy()
        ledger = self.ledger()
        before = ledger.get(name)
        token = before.token if before else secrets.token_urlsafe(24)  # 置き直しても鍵は変えない
        image = f"{IMAGE_REPO}/{name}:{commit[:12]}"
        deployment = Deployment(
            name=name,
            product=product,
            pr=pr,
            image=image,
            port=deploy.port,
            token=token,
            basic_hash=before.basic_hash if before else self._hash(token),
            public=before.public if before else False,
            mcp_path=deploy.mcp_path,
        )
        if problems := placement_problems(ledger, deployment, self.limits):
            raise DeliveryError("；".join(problems))
        try:
            self.client.images.build(path=str(source), dockerfile=deploy.dockerfile, tag=image, rm=True)
        except docker.errors.BuildError as error:
            log = "".join(str(chunk.get("stream", chunk.get("error", ""))) for chunk in error.build_log)
            raise DeliveryError(f"配達のイメージを作れない：{log[-3000:]}") from error
        self._start(deployment)
        ledger = ledger.put(deployment)
        self._save(ledger)
        self._reload(ledger)
        self._wait_healthy(deployment, deploy.health)
        return Delivered(name=name, url=self.url_of(name), token=token)

    def _start(self, deployment: Deployment) -> None:
        name = app_container(deployment.name)
        current = self._existing(name)
        if current is not None:
            current.remove(force=True)
        self.client.containers.run(  # type: ignore[call-overload]  # docker の型の restart_policy が狭い
            deployment.image,
            name=name,
            detach=True,
            network=self.network,
            mem_limit=f"{self.limits.memory_mb}m",
            nano_cpus=int(self.limits.cpus * 1e9),
            read_only=True,
            tmpfs={"/tmp": "size=64m"},  # noqa: S108 - コンテナの中の一時の場所
            security_opt=["no-new-privileges"],
            cap_drop=["ALL"],
            environment={
                "OTEL_EXPORTER_OTLP_ENDPOINT": collector.AGENT_ENDPOINT,
                "OTEL_SERVICE_NAME": deployment.name,
            },
            restart_policy={"Name": "unless-stopped"},
            labels={LABEL: "delivery-app", SCOPE: self.caddy_name, "buildia.delivery": deployment.name},
        )

    def _wait_healthy(self, deployment: Deployment, health: str, timeout_s: float = 90.0) -> None:
        """Caddy を通して、鍵つきで生きているかの道を叩く（道と鍵も一緒に確かめる）。"""
        request = urllib.request.Request(  # 自分の機械の中（127.0.0.1）だけ
            f"http://127.0.0.1:{self.host_port}{health}",
            headers={"Host": f"{deployment.name}.{self.domain}", "Authorization": f"Bearer {deployment.token}"},
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 外へのプロキシを通さない
        deadline, last = time.monotonic() + timeout_s, ""
        while time.monotonic() < deadline:
            try:
                with opener.open(request, timeout=3) as response:
                    if response.status == 200:
                        return
                    last = str(response.status)
            except urllib.error.HTTPError as error:
                last = str(error.code)
            except OSError as error:
                last = str(error)
            time.sleep(1)
        container = self._existing(app_container(deployment.name))
        logs = container.logs(tail=50).decode(errors="replace") if container else ""
        raise DeliveryError(f"{deployment.name} が {health} に 200 を返さない（最後：{last}）\n{logs}")

    def remove(self, name: str) -> None:
        """配達を消す（コンテナ・台帳の行・Caddy の道・イメージ）。無ければ何もしない。"""
        ledger = self.ledger()
        found = ledger.get(name)
        container = self._existing(app_container(name))
        if container is not None:
            container.remove(force=True)
        if found is None:
            return
        ledger = ledger.remove(name)
        self._save(ledger)
        if self._existing(self.caddy_name) is not None:
            self._reload(ledger)
        for image in self.client.images.list(name=f"{IMAGE_REPO}/{name}"):
            with contextlib.suppress(docker.errors.APIError):  # ほかのタグが使っていれば、次の片付けで消える
                self.client.images.remove(image.id or "", force=True)

    def stop(self) -> None:
        """Caddy とすべてのアプリを止める（台帳は残す。ensure_caddy と deliver で戻せる）。"""
        for container in self.client.containers.list(all=True, filters={"label": f"{SCOPE}={self.caddy_name}"}):
            container.remove(force=True)

    def teardown(self) -> None:
        """試しの片付け：stop に加えて、ネットワークも消す（Collector など、つないだものは外す）。"""
        self.stop()
        for network in self.client.networks.list(names=[self.network]):
            network.reload()
            for container in network.containers:
                with contextlib.suppress(docker.errors.APIError):
                    network.disconnect(container, force=True)
            network.remove()
