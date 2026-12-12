"""Collector の設定と起こし方（観測の設計の「集め方と置き場」、#113）。Docker は作り物で確かめる。"""

import http.server
import threading
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import docker.errors
import pytest
import yaml

from buildia.adapters import collector


def config() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(collector.config_text())
    return loaded


def test_the_image_is_pinned_by_digest() -> None:
    assert "@sha256:" in collector.IMAGE


def test_each_signal_goes_to_its_own_file_under_the_mount() -> None:
    c = config()
    pipelines = c["service"]["pipelines"]
    for signal in ("traces", "metrics", "logs"):
        (exporter,) = pipelines[signal]["exporters"]
        path = c["exporters"][exporter]["path"]
        assert path == f"{collector.MOUNT}/{signal}.jsonl"
        assert c["exporters"][exporter]["format"] == "json"
        assert pipelines[signal]["receivers"] == ["otlp"]
        assert pipelines[signal]["processors"][0] == "memory_limiter"  # 先に量を絞る


def test_old_files_are_kept() -> None:
    for name in ("file/traces", "file/metrics", "file/logs"):
        assert config()["exporters"][name]["rotation"]["max_backups"] == 0  # 0 は「消さない」


def test_the_receiver_listens_inside_the_container_on_otlp_http() -> None:
    assert config()["receivers"]["otlp"]["protocols"] == {"http": {"endpoint": "0.0.0.0:4318"}}


def fake_client(existing: MagicMock | None = None) -> MagicMock:
    client = MagicMock()
    client.networks.list.return_value = []

    def get(name: str) -> MagicMock:
        if existing is None or name in collector.OLD_NAMES:
            raise docker.errors.NotFound("無い")
        return existing

    client.containers.get.side_effect = get
    return client


def test_the_collector_is_started_on_its_network_and_only_on_localhost(tmp_path: Path) -> None:
    client = fake_client()
    endpoint = collector.ensure(tmp_path, client=client, port=14318)
    assert endpoint == "http://127.0.0.1:14318"
    client.networks.create.assert_called_once_with(collector.NETWORK, driver="bridge")
    kwargs = client.containers.run.call_args.kwargs
    assert client.containers.run.call_args.args[0] == collector.IMAGE
    assert kwargs["name"] == collector.NAME
    assert kwargs["ports"] == {"4318/tcp": ("127.0.0.1", 14318)}
    assert kwargs["network"] == collector.NETWORK
    assert kwargs["mem_limit"] == collector.MEMORY
    assert kwargs["restart_policy"] == {"Name": "unless-stopped"}
    assert kwargs["detach"] is True
    mounts = {m["Target"]: m for m in kwargs["mounts"]}
    assert mounts[collector.MOUNT]["Source"] == str(tmp_path / "telemetry")
    assert mounts[collector.CONFIG_TARGET]["ReadOnly"] is True
    assert (tmp_path / "telemetry").is_dir()


def test_an_old_collector_is_replaced(tmp_path: Path) -> None:
    old = MagicMock(status="running", attrs={"Config": {"Image": "otel/old"}})
    client = fake_client(old)
    collector.ensure(tmp_path, client=client)
    old.remove.assert_called_once_with(force=True)
    client.containers.run.assert_called_once()


def test_roles_reach_the_collector_by_its_name_on_the_network() -> None:
    assert f"http://{collector.ALIAS}:4318" == collector.AGENT_ENDPOINT


# Mac での測り（#139）で、ほかの道具の Collector が 127.0.0.1:4318 を先に使っていた。送った記録がそちらに届き、
# 404 で捨てられていた。Mac 側の受け口は OTLP の標準のポートを避け、起きたかの確かめも 2xx だけを成功にする


def running_on(host_port: int) -> MagicMock:
    return MagicMock(
        status="running",
        attrs={
            "Config": {"Image": collector.IMAGE},
            "HostConfig": {"PortBindings": {"4318/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(host_port)}]}},
        },
    )


def test_the_mac_side_port_avoids_the_standard_otlp_port(tmp_path: Path) -> None:
    assert collector.HOST_PORT != 4318
    client = fake_client()
    assert collector.ensure(tmp_path, client=client) == f"http://127.0.0.1:{collector.HOST_PORT}"
    assert client.containers.run.call_args.kwargs["ports"] == {"4318/tcp": ("127.0.0.1", collector.HOST_PORT)}


def test_a_collector_on_another_port_is_replaced(tmp_path: Path) -> None:
    old = running_on(4318)
    client = fake_client(old)
    collector.ensure(tmp_path, client=client)
    old.remove.assert_called_once_with(force=True)
    client.containers.run.assert_called_once()


def test_a_collector_on_the_same_port_is_kept(tmp_path: Path) -> None:
    client = fake_client(running_on(collector.HOST_PORT))
    client.networks.list.return_value = [MagicMock()]
    collector.ensure(tmp_path, client=client)
    client.containers.run.assert_not_called()
    client.networks.create.assert_not_called()


class _NotFound(http.server.BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        self.send_response(404)
        self.end_headers()

    def log_message(self, *args: object) -> None:
        pass


def test_wait_ready_does_not_accept_some_other_server() -> None:
    server = http.server.HTTPServer(("127.0.0.1", 0), _NotFound)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(RuntimeError, match="Collector"):
            collector.wait_ready(f"http://127.0.0.1:{server.server_port}", timeout_s=1)
    finally:
        server.shutdown()
