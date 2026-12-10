"""通信を絞るプロキシ（#145）。python -m application_creator.agent.egress で動かす。

役のコンテナから外へ出る、ただ 1 つの道。HTTPS の CONNECT だけを受け、決まり（core/egress.py）に合う名前だけ、
公開のアドレスにつなぐ。ほかはすべて 403 で断る。口は 2 つ（絞った口と、調査役の Web の口）。

記録には、通した・断ったことと、名前とポートだけを書く。ヘッダー（認証の情報が入りうる）と中身は書かない。
エージェントのイメージで、ふつうのユーザーのまま動く。core だけに依存する。
"""

import asyncio
import contextlib
import logging
import os
import re
import socket
import sys
from collections.abc import Awaitable, Callable

from application_creator.core import egress

log = logging.getLogger(__name__)

Resolver = Callable[[str, int], Awaitable[list[str]]]

HEAD_LIMIT = 16 * 1024
TIMEOUT_S = 10.0
IDLE_S = 15 * 60.0  # 長い返事（ストリーム）もあるので長めに。何も流れなければ閉じる
_SAFE = re.compile(r"[^a-z0-9.\-\[\]:]")


async def system_resolve(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


def _shown(host: str) -> str:
    """記録に書くための名前（知らない文字は伏せ、長さも切る）。"""
    return _SAFE.sub("?", host.lower())[:100]


async def _reply(writer: asyncio.StreamWriter, status: str) -> None:
    with contextlib.suppress(OSError):
        writer.write(f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
        await writer.drain()


async def _close(writer: asyncio.StreamWriter) -> None:
    writer.close()
    with contextlib.suppress(OSError):
        await writer.wait_closed()


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await asyncio.wait_for(reader.read(64 * 1024), IDLE_S):
            writer.write(data)
            await writer.drain()
        if writer.can_write_eof():
            writer.write_eof()
    except (OSError, TimeoutError):
        writer.close()


class EgressProxy:
    """1 つの口。resolve と address_ok は、テストで手元のこだまに向けるために差し替えられる。"""

    def __init__(
        self,
        policy: egress.Policy,
        *,
        resolve: Resolver = system_resolve,
        address_ok: Callable[[str], bool] = egress.public_address,
        timeout_s: float = TIMEOUT_S,
    ) -> None:
        self.policy = policy
        self.resolve = resolve
        self.address_ok = address_ok
        self.timeout_s = timeout_s

    async def serve(self, host: str, port: int) -> asyncio.Server:
        return await asyncio.start_server(self.handle, host, port, limit=HEAD_LIMIT)

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            await self._handle(reader, writer)
        finally:
            await _close(writer)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), self.timeout_s)
        except (TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, OSError):
            return
        line = head.split(b"\r\n", 1)[0].decode("latin-1")
        target = egress.parse_connect(line)
        if target is None:
            log.info("denied %s (CONNECT ではない)", _shown(line.split(" ", 1)[0]))
            await _reply(writer, "403 Forbidden")
            return
        host, port = target
        shown = f"{_shown(host)}:{port}"
        if reason := self.policy.check(host, port):
            return await self._deny(writer, shown, reason)
        try:
            addresses = await asyncio.wait_for(self.resolve(egress.normalize(host), port), self.timeout_s)
        except (OSError, TimeoutError):
            return await self._deny(writer, shown, "名前を引けない", "502 Bad Gateway")
        if not addresses or not all(self.address_ok(a) for a in addresses):
            return await self._deny(writer, shown, "内側のアドレスに引ける名前")
        try:
            upstream_reader, upstream_writer = await asyncio.wait_for(
                asyncio.open_connection(addresses[0], port), self.timeout_s
            )
        except (OSError, TimeoutError):
            return await self._deny(writer, shown, "つながらない", "502 Bad Gateway")
        log.info("allowed %s", shown)
        try:
            await _reply(writer, "200 Connection Established")
            await asyncio.gather(_pipe(reader, upstream_writer), _pipe(upstream_reader, writer))
        finally:
            await _close(upstream_writer)

    async def _deny(self, writer: asyncio.StreamWriter, shown: str, reason: str, status: str = "403 Forbidden") -> None:
        log.info("denied %s (%s)", shown, reason)
        await _reply(writer, status)


async def serve_forever(extra: tuple[str, ...]) -> None:
    servers = [
        await EgressProxy(egress.strict(extra)).serve("0.0.0.0", egress.STRICT_PORT),  # noqa: S104 - 内側のネットワークで待つ
        await EgressProxy(egress.web()).serve("0.0.0.0", egress.WEB_PORT),  # noqa: S104 - 同じ
    ]
    log.info("待ち受け：%d（絞った口）、%d（Web の口）", egress.STRICT_PORT, egress.WEB_PORT)
    await asyncio.gather(*(s.serve_forever() for s in servers))


def main() -> int:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(message)s")
    extra = egress.parse_allow(os.environ.get(egress.ALLOW_ENV))
    asyncio.run(serve_forever(extra))
    return 0


if __name__ == "__main__":
    sys.exit(main())
