"""通信を絞るプロキシ（#145）。手元の TCP のこだま（echo）を相手に、同じプロセスの中で確かめる。

本物のプロキシは 127.0.0.1 などの内側のアドレスへつながない。ここでは名前の引き方とアドレスの検査を
差し替えて、試しの名前（allowed.test）を手元のこだまに向ける。
"""

import asyncio
import logging
from collections.abc import AsyncIterator

import pytest

from application_creator.agent.egress import EgressProxy
from application_creator.core.egress import Policy, public_address


async def echo(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    while data := await reader.read(1024):
        writer.write(data)
        await writer.drain()
    writer.close()


async def local_resolve(host: str, port: int) -> list[str]:
    return ["127.0.0.1"]


class Harness:
    def __init__(self, proxy_port: int, echo_port: int) -> None:
        self.proxy_port = proxy_port
        self.echo_port = echo_port

    async def ask(self, request: bytes) -> tuple[bytes, asyncio.StreamReader, asyncio.StreamWriter]:
        reader, writer = await asyncio.open_connection("127.0.0.1", self.proxy_port)
        writer.write(request)
        await writer.drain()
        status = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
        return status, reader, writer


def anywhere(address: str) -> bool:
    return True


def connect(host: str, port: int, *headers: str) -> bytes:
    lines = [f"CONNECT {host}:{port} HTTP/1.1", f"Host: {host}:{port}", *headers, "", ""]
    return "\r\n".join(lines).encode()


async def harness_for(policy_hosts: set[str], *, check_address: bool = False) -> AsyncIterator[Harness]:
    # ポートはこだまのものを後で決めるので、ここでは全部のポートを許す Policy を作れない。先にこだまを起こす
    echo_server = await asyncio.start_server(echo, "127.0.0.1", 0)
    echo_port = echo_server.sockets[0].getsockname()[1]
    policy = Policy(hosts=frozenset(policy_hosts), ports=frozenset({echo_port}))
    proxy = EgressProxy(policy, resolve=local_resolve, address_ok=public_address if check_address else anywhere)
    proxy_server = await proxy.serve("127.0.0.1", 0)
    try:
        yield Harness(proxy_server.sockets[0].getsockname()[1], echo_port)
    finally:
        proxy_server.close()
        echo_server.close()


def run(coro: object) -> None:
    asyncio.run(coro)  # type: ignore[arg-type]


def test_an_allowed_host_is_tunnelled() -> None:
    async def scenario() -> None:
        async for h in harness_for({"allowed.test"}):
            status, reader, writer = await h.ask(connect("allowed.test", h.echo_port))
            assert status.startswith(b"HTTP/1.1 200")
            writer.write(b"hello")
            await writer.drain()
            assert await asyncio.wait_for(reader.readexactly(5), 5) == b"hello"
            writer.close()

    run(scenario())


def test_a_host_outside_the_list_is_refused() -> None:
    async def scenario() -> None:
        async for h in harness_for({"allowed.test"}):
            status, _, writer = await h.ask(connect("evil.test", h.echo_port))
            assert status.startswith(b"HTTP/1.1 403")
            writer.close()

    run(scenario())


def test_a_plain_http_request_is_refused() -> None:
    async def scenario() -> None:
        async for h in harness_for({"allowed.test"}):
            status, _, writer = await h.ask(b"GET http://allowed.test/ HTTP/1.1\r\nHost: allowed.test\r\n\r\n")
            assert status.startswith(b"HTTP/1.1 403")
            writer.close()

    run(scenario())


def test_a_name_that_resolves_to_a_private_address_is_refused() -> None:
    async def scenario() -> None:
        async for h in harness_for({"allowed.test"}, check_address=True):
            status, _, writer = await h.ask(connect("allowed.test", h.echo_port))
            assert status.startswith(b"HTTP/1.1 403")
            writer.close()

    run(scenario())


def test_the_log_has_host_and_port_but_never_headers(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="application_creator.agent.egress")

    async def scenario() -> None:
        async for h in harness_for({"allowed.test"}):
            for host in ("allowed.test", "evil.test"):
                _, _, writer = await h.ask(connect(host, h.echo_port, "Proxy-Authorization: Basic c2VjcmV0"))
                writer.close()
            await asyncio.sleep(0.05)
            assert f"allowed allowed.test:{h.echo_port}" in caplog.text
            assert f"denied evil.test:{h.echo_port}" in caplog.text

    run(scenario())
    assert "c2VjcmV0" not in caplog.text
    assert "Proxy-Authorization" not in caplog.text
