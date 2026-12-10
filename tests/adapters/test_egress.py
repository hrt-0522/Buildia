"""通信を絞るプロキシのコンテナと、内側のネットワークの起こし方（#145）。Docker は作り物で確かめる。"""

from typing import Any
from unittest.mock import MagicMock

import docker.errors
import pytest

from application_creator.adapters import collector, egress
from application_creator.core import egress as rules

IMAGE = "application-creator-agent:abc"


def network(name: str, internal: bool) -> MagicMock:
    net = MagicMock()
    net.name = name
    net.attrs = {"Internal": internal}
    return net


def fake_client(
    *, nets: dict[str, MagicMock] | None = None, containers: dict[str, MagicMock] | None = None
) -> MagicMock:
    client = MagicMock()
    nets = {} if nets is None else nets
    containers = {} if containers is None else containers

    def listed(names: list[str]) -> list[MagicMock]:
        return [nets[n] for n in names if n in nets]

    def create(name: str, **kwargs: Any) -> MagicMock:
        nets[name] = network(name, bool(kwargs.get("internal")))
        return nets[name]

    def get_container(name: str) -> MagicMock:
        if name not in containers:
            raise docker.errors.NotFound("無い")
        return containers[name]

    client.networks.list.side_effect = listed
    client.networks.create.side_effect = create
    client.networks.get.side_effect = lambda name: nets[name]
    client.containers.get.side_effect = get_container
    client.created = nets
    return client


def test_the_inside_network_is_internal_and_the_proxy_joins_both_sides() -> None:
    client = fake_client()
    assert egress.ensure(IMAGE, client=client) == egress.NETWORK
    client.networks.create.assert_any_call(egress.NETWORK, driver="bridge", internal=True)
    args, kwargs = client.containers.run.call_args
    assert args[0] == IMAGE
    assert kwargs["name"] == egress.NAME
    assert kwargs["entrypoint"] == ["python", "-m", "application_creator.agent.egress"]
    assert kwargs["user"] == "agent"
    assert kwargs["cap_drop"] == ["ALL"]
    assert kwargs["security_opt"] == ["no-new-privileges"]
    assert kwargs["read_only"] is True
    assert kwargs["mem_limit"] == egress.MEMORY
    assert kwargs["network"] == egress.OUTSIDE  # 外へ出る側
    assert kwargs["restart_policy"] == {"Name": "unless-stopped"}
    assert "ports" not in kwargs  # Mac の側には開かない
    proxy = client.containers.run.return_value
    client.created[egress.NETWORK].connect.assert_called_once_with(proxy, aliases=[rules.ALIAS])


def test_extra_hosts_are_handed_to_the_proxy() -> None:
    client = fake_client()
    egress.ensure(IMAGE, client=client, extra_hosts=("github.com",))
    assert client.containers.run.call_args.kwargs["environment"] == {rules.ALLOW_ENV: "github.com"}


def test_a_network_with_the_name_that_is_not_internal_is_refused() -> None:
    client = fake_client(nets={egress.NETWORK: network(egress.NETWORK, internal=False)})
    with pytest.raises(RuntimeError, match="internal"):
        egress.ensure(IMAGE, client=client)
    client.containers.run.assert_not_called()


def running_proxy(image: str = IMAGE, allow: str = "") -> MagicMock:
    return MagicMock(
        status="running",
        attrs={
            "Config": {"Image": image, "Env": [f"{rules.ALLOW_ENV}={allow}", "PATH=/usr/bin"]},
            "NetworkSettings": {"Networks": {egress.OUTSIDE: {}, egress.NETWORK: {}}},
        },
    )


def test_a_running_proxy_with_the_same_image_and_list_is_kept() -> None:
    nets = {egress.NETWORK: network(egress.NETWORK, True), egress.OUTSIDE: network(egress.OUTSIDE, False)}
    client = fake_client(nets=nets, containers={egress.NAME: running_proxy()})
    egress.ensure(IMAGE, client=client)
    client.containers.run.assert_not_called()


@pytest.mark.parametrize("proxy", [running_proxy(image="old"), running_proxy(allow="github.com")])
def test_a_proxy_with_another_image_or_list_is_replaced(proxy: MagicMock) -> None:
    nets = {egress.NETWORK: network(egress.NETWORK, True), egress.OUTSIDE: network(egress.OUTSIDE, False)}
    client = fake_client(nets=nets, containers={egress.NAME: proxy})
    egress.ensure(IMAGE, client=client)
    proxy.remove.assert_called_once_with(force=True)
    client.containers.run.assert_called_once()


def test_the_collector_is_reachable_from_the_inside_network() -> None:
    otel = MagicMock(attrs={"NetworkSettings": {"Networks": {collector.NETWORK: {}}}})
    client = fake_client(containers={collector.NAME: otel})
    egress.ensure(IMAGE, client=client)
    client.created[egress.NETWORK].connect.assert_any_call(otel, aliases=[collector.ALIAS])


def test_a_collector_already_inside_is_not_connected_twice() -> None:
    otel = MagicMock(attrs={"NetworkSettings": {"Networks": {collector.NETWORK: {}, egress.NETWORK: {}}}})
    nets = {egress.NETWORK: network(egress.NETWORK, True), egress.OUTSIDE: network(egress.OUTSIDE, False)}
    client = fake_client(nets=nets, containers={collector.NAME: otel, egress.NAME: running_proxy()})
    egress.ensure(IMAGE, client=client)
    nets[egress.NETWORK].connect.assert_not_called()


def test_stop_removes_the_proxy() -> None:
    proxy = MagicMock()
    client = fake_client(containers={egress.NAME: proxy})
    egress.stop(client=client)
    proxy.remove.assert_called_once_with(force=True)
