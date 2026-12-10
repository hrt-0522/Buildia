"""Collector の設定と起こし方（観測の設計の「集め方と置き場」、#113）。Docker は作り物で確かめる。"""

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import docker.errors
import yaml

from application_creator.adapters import collector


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
    if existing is None:
        client.containers.get.side_effect = docker.errors.NotFound("無い")
    else:
        client.containers.get.return_value = existing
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


def test_a_running_collector_with_the_same_image_is_kept(tmp_path: Path) -> None:
    running = MagicMock(status="running", attrs={"Config": {"Image": collector.IMAGE}})
    client = fake_client(running)
    client.networks.list.return_value = [MagicMock()]
    collector.ensure(tmp_path, client=client)
    client.containers.run.assert_not_called()
    client.networks.create.assert_not_called()


def test_an_old_collector_is_replaced(tmp_path: Path) -> None:
    old = MagicMock(status="running", attrs={"Config": {"Image": "otel/old"}})
    client = fake_client(old)
    collector.ensure(tmp_path, client=client)
    old.remove.assert_called_once_with(force=True)
    client.containers.run.assert_called_once()


def test_roles_reach_the_collector_by_its_name_on_the_network() -> None:
    assert f"http://{collector.ALIAS}:4318" == collector.AGENT_ENDPOINT
