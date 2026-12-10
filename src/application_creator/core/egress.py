"""本物の役のコンテナの通信先を絞る決まり（#145、docs/security.md の T5）。

役のコンテナは、外へ出られない Docker のネットワーク（internal）にだけ入る。外へ出る道は、同じネットワークの
プロキシ（名前は egress）を通る HTTPS の CONNECT だけ。プロキシは口を 2 つ持つ。

- 絞った口（STRICT_PORT）：Anthropic の API とパッケージの置き場だけ。ほとんどの役
- Web の口（WEB_PORT）：公開の名前の 443 番ならどこでも。Web を読む道具（WebFetch・WebSearch）を持つ役（調査役）だけ

どちらの口も、アドレスの直書き・内側の名前・内側のアドレスに引ける名前は通さない。決まりはここ（純粋な関数）に、
プロキシそのものは agent/egress.py に、コンテナとネットワークの起こし方は adapters/egress.py に置く。
"""

import ipaddress
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

STRICT_HOSTS = ("api.anthropic.com", "pypi.org", "files.pythonhosted.org", "registry.npmjs.org")
ALLOW_ENV = "APPLICATION_CREATOR_EGRESS_ALLOW"  # 足す名前（カンマ区切り）。Mac の側で読み、プロキシに渡す
ALIAS = "egress"  # 内側のネットワークでのプロキシの名前
STRICT_PORT = 3128
WEB_PORT = 3129
HTTPS = 443
WEB_TOOLS = frozenset({"WebFetch", "WebSearch"})
NO_PROXY = "collector,localhost,127.0.0.1"  # Collector と、コンテナの中の AWS Emulator は直接

_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".localdomain", ".home.arpa", ".lan")
_CONNECT = re.compile(r"^CONNECT (\S+):(\d{1,5}) HTTP/1\.[01]$")


def normalize(host: str) -> str:
    return host.strip().lower().removesuffix(".")


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return True


def name_problem(host: str) -> str | None:
    """公開の名前として通せないときは、その理由。通せるなら None。"""
    problems = (
        (not host, "名前が空"),
        (_is_ip(host), "アドレスの直書き"),
        (len(host) > 253 or not all(_LABEL.match(label) for label in host.split(".")), "名前の形が正しくない"),
        ("." not in host, "点の無い名前（内側の名前）"),
        (host == "localhost" or host.endswith(_LOCAL_SUFFIXES), "内側の名前"),
        (host.rsplit(".", 1)[-1].isdigit(), "名前の形が正しくない"),
    )
    return next((reason for bad, reason in problems if bad), None)


@dataclass(frozen=True)
class Policy:
    """プロキシの 1 つの口の決まり。web なら公開の名前はどこでも、そうでなければ hosts だけ。"""

    hosts: frozenset[str] = frozenset()
    web: bool = False
    ports: frozenset[int] = field(default=frozenset({HTTPS}))

    def check(self, host: str, port: int) -> str | None:
        """通さない理由。通すなら None。"""
        name = normalize(host)
        if problem := name_problem(name):
            return problem
        if port not in self.ports:
            return "443 のほかのポート"
        if not self.web and name not in self.hosts:
            return "許した名前ではない"
        return None


def strict(extra: Iterable[str] = ()) -> Policy:
    return Policy(hosts=frozenset((*STRICT_HOSTS, *(normalize(h) for h in extra))))


def web() -> Policy:
    return Policy(web=True)


def parse_allow(text: str | None) -> tuple[str, ...]:
    """足す名前（カンマ区切り）。公開の名前でなければ ValueError（ワイルドカードやポートも断る）。"""
    hosts = []
    for raw in (text or "").split(","):
        host = normalize(raw)
        if not host:
            continue
        if problem := name_problem(host):
            raise ValueError(f"通信を許す名前にできない（{problem}）：{raw.strip()!r}")
        hosts.append(host)
    return tuple(hosts)


def public_address(address: str) -> bool:
    """つないでよいアドレスか（公開のものだけ。内側・手元・リンクローカル・メタデータは断る）。"""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global


def parse_connect(line: str) -> tuple[str, int] | None:
    """CONNECT の最初の行から、名前とポート。CONNECT でなければ None。"""
    match = _CONNECT.match(line)
    if match is None:
        return None
    port = int(match.group(2))
    if not 0 < port < 65536:
        return None
    return match.group(1), port


def needs_web(tools: Iterable[str]) -> bool:
    return bool(WEB_TOOLS & set(tools))


def proxy_env(web: bool) -> dict[str, str]:
    """役のコンテナに渡す環境変数。どの道具も、外へはプロキシを通る。"""
    proxy = f"http://{ALIAS}:{WEB_PORT if web else STRICT_PORT}"
    return {
        "HTTPS_PROXY": proxy,
        "HTTP_PROXY": proxy,
        "https_proxy": proxy,
        "http_proxy": proxy,
        "NO_PROXY": NO_PROXY,
        "no_proxy": NO_PROXY,
        # 自動の更新や利用状況の送信など、仕事に要らない通信を止める（どのみち通さない）
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }
