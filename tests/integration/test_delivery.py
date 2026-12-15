"""手元の配達先（M23 #252）：Docker と Caddy で、置く・鍵・消す を本物で確かめる。

アプリは小さな作り物（/health のファイルを返す）。Caddy とネットワークは試しごとの名前にする。
"""

import base64
import os
import socket
import urllib.error
import urllib.request
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from buildia.adapters.delivery import CADDY_IMAGE, DockerDelivery
from buildia.core.delivery import app_container
from buildia.core.profiles import ProfileDeploy
from tests.integration.conftest import docker_available

# 作り物のアプリは、Caddy のイメージ（配達で使うものと同じ）でファイルを返すだけ。取るイメージを増やさない
APP_DOCKERFILE = f"""\
FROM {CADDY_IMAGE}
# 写しは file capability（cap_net_bind_service）を持たない。配達はすべての権限を落とすので、そのままでは動かない
RUN mkdir /srv/app && echo ok > /srv/app/health && cp /usr/bin/caddy /usr/local/bin/plain-caddy
USER 10001
ENV XDG_DATA_HOME=/tmp XDG_CONFIG_HOME=/tmp
EXPOSE 8000
CMD ["plain-caddy", "file-server", "--listen", ":8000", "--root", "/srv/app"]
"""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture
def delivery(tmp_path: Path) -> Iterator[DockerDelivery]:
    if not docker_available():
        if os.environ.get("BUILDIA_REQUIRE_DOCKER") == "1":
            pytest.fail("Docker が使えない（BUILDIA_REQUIRE_DOCKER=1）")
        pytest.skip("Docker が使えない")
    suffix = uuid.uuid4().hex[:8]
    target = DockerDelivery(
        tmp_path / "root", host_port=_free_port(), caddy_name=f"buildia-caddy-test-{suffix}", network=f"bt-{suffix}"
    )
    try:
        yield target
    finally:
        target.teardown()


def _get(port: int, host: str, path: str = "/health", auth: str | None = None) -> int:
    headers = {"Host": host}
    if auth:
        headers["Authorization"] = auth
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=5) as response:
            return int(response.status)
    except urllib.error.HTTPError as error:
        return error.code


def test_deliver_lock_and_remove(delivery: DockerDelivery, tmp_path: Path) -> None:
    source = tmp_path / "app"
    source.mkdir()
    (source / "Dockerfile").write_text(APP_DOCKERFILE, encoding="utf-8")
    product = f"t{uuid.uuid4().hex[:6]}"

    delivered = delivery.deliver(product, source, ProfileDeploy(port=8000, health="/health"), "abc123def4567890")

    deployment = delivery.ledger().get(product)
    assert deployment is not None
    assert delivered.token == deployment.token
    host = f"{product}.{delivery.domain}"
    assert delivered.url == f"http://{host}:{delivery.host_port}"
    assert _get(delivery.host_port, host) == 401  # 既定で鍵
    assert _get(delivery.host_port, host, auth=f"Bearer {deployment.token}") == 200
    basic = base64.b64encode(f"buildia:{deployment.token}".encode()).decode()
    assert _get(delivery.host_port, host, auth=f"Basic {basic}") == 200
    assert _get(delivery.host_port, host, auth="Bearer wrong") == 401
    assert _get(delivery.host_port, f"nobody.{delivery.domain}") == 404
    portal = delivery.ledger().portal  # 合鍵はどのアプリも、入口のページも開ける（#254）
    assert portal is not None
    assert _get(delivery.host_port, host, auth=f"Bearer {portal.token}") == 200
    master = base64.b64encode(f"buildia:{portal.token}".encode()).decode()
    assert _get(delivery.host_port, host, auth=f"Basic {master}") == 200
    assert _get(delivery.host_port, delivery.domain) == 401
    assert _get(delivery.host_port, delivery.domain, auth=f"Basic {master}") == 200
    ledger = delivery.folder / "deployments.json"
    assert ledger.stat().st_mode & 0o077 == 0  # 鍵を持つので、持ち主だけ

    again = delivery.deliver(product, source, ProfileDeploy(port=8000, health="/health"), "fedcba9876543210")
    assert again.token == deployment.token  # 置き直しても鍵は変えない
    assert len(delivery.ledger().deployments) == 1

    delivery.remove(product)
    assert _get(delivery.host_port, host, auth=f"Bearer {deployment.token}") == 404
    assert delivery.ledger().deployments == []
    names = [c.name for c in delivery.client.containers.list(all=True)]
    assert app_container(product) not in names


def test_teardown_removes_the_network_even_with_others_attached(delivery: DockerDelivery) -> None:
    """Collector のように、あとからつないだものがいてもネットワークを消せる（Mac の試しで止まった）。"""
    delivery.ensure_caddy()
    other = delivery.client.containers.run(
        CADDY_IMAGE, ["caddy", "run"], detach=True, name=f"{delivery.caddy_name}-other", network=delivery.network
    )
    try:
        delivery.teardown()
        assert delivery.client.networks.list(names=[delivery.network]) == []
    finally:
        other.remove(force=True)
