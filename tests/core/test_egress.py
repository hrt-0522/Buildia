"""本物の役のコンテナの通信先を絞る決まり（#145、docs/security.md の T5）。"""

import pytest

from application_creator.core import egress
from application_creator.core.env import forbidden_keys


@pytest.mark.parametrize("host", ["api.anthropic.com", "pypi.org", "files.pythonhosted.org", "registry.npmjs.org"])
def test_the_strict_list_lets_the_api_and_the_package_registries_through(host: str) -> None:
    assert egress.strict().check(host, 443) is None


def test_hosts_are_matched_without_case_and_trailing_dot() -> None:
    assert egress.strict().check("API.Anthropic.com.", 443) is None


@pytest.mark.parametrize(
    "host",
    [
        "example.com",
        "evil.api.anthropic.com",  # 下の名前も通さない（ちょうど同じ名前だけ）
        "api.anthropic.com.evil.com",
        "anthropic.com",
    ],
)
def test_the_strict_list_refuses_other_hosts(host: str) -> None:
    assert egress.strict().check(host, 443) is not None


def test_only_port_443_is_allowed() -> None:
    assert egress.strict().check("pypi.org", 80) is not None
    assert egress.strict().check("pypi.org", 22) is not None
    assert egress.web().check("example.com", 80) is not None
    assert egress.web().check("example.com", 8443) is not None


def test_the_web_mode_lets_any_public_name_through_on_443() -> None:
    assert egress.web().check("example.com", 443) is None
    assert egress.web().check("docs.python.org", 443) is None


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1",
        "10.0.0.1",
        "169.254.169.254",
        "1.1.1.1",  # 公開のアドレスでも、名前でなければ通さない
        "[::1]",
        "::1",
        "localhost",
        "foo.localhost",
        "collector",  # Docker のネットワークの中の名前（点の無いもの）
        "egress",
        "host.docker.internal",
        "printer.local",
        "",
        "a..b",
        "-bad.example.com",
        "x" * 64 + ".com",
        "exa mple.com",
    ],
)
def test_ip_literals_and_local_names_are_refused_in_both_modes(host: str) -> None:
    assert egress.web().check(host, 443) is not None
    assert egress.strict(extra=(host,) if host else ()).check(host, 443) is not None


def test_extra_hosts_come_from_a_comma_separated_list() -> None:
    extra = egress.parse_allow(" github.com, Codeload.GitHub.com ,,")
    assert extra == ("github.com", "codeload.github.com")
    policy = egress.strict(extra)
    assert policy.check("github.com", 443) is None
    assert policy.check("codeload.github.com", 443) is None
    assert egress.parse_allow(None) == ()
    assert egress.parse_allow("") == ()


@pytest.mark.parametrize("bad", ["127.0.0.1", "localhost", "*.example.com", "example.com:8443"])
def test_extra_hosts_must_be_plain_public_names(bad: str) -> None:
    with pytest.raises(ValueError, match="通信を許す名前"):
        egress.parse_allow(bad)


@pytest.mark.parametrize(
    ("address", "ok"),
    [
        ("93.184.215.14", True),
        ("2606:4700::6810:84e5", True),
        ("127.0.0.1", False),
        ("10.1.2.3", False),
        ("172.17.0.1", False),
        ("192.168.5.2", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("::1", False),
        ("fd00::1", False),
        ("::ffff:127.0.0.1", False),
        ("0.0.0.0", False),  # noqa: S104 - アドレスとして調べるだけ
        ("not-an-ip", False),
    ],
)
def test_only_public_addresses_may_be_dialled(address: str, ok: bool) -> None:
    assert egress.public_address(address) is ok


@pytest.mark.parametrize(
    ("line", "target"),
    [
        ("CONNECT api.anthropic.com:443 HTTP/1.1", ("api.anthropic.com", 443)),
        ("CONNECT [::1]:443 HTTP/1.1", ("[::1]", 443)),
        ("GET http://example.com/ HTTP/1.1", None),
        ("CONNECT example.com HTTP/1.1", None),
        ("CONNECT example.com:http HTTP/1.1", None),
        ("CONNECT example.com:99999 HTTP/1.1", None),
        ("CONNECT example.com:443", None),
        ("", None),
    ],
)
def test_only_connect_requests_are_understood(line: str, target: tuple[str, int] | None) -> None:
    assert egress.parse_connect(line) == target


def test_tools_that_read_the_web_choose_the_web_port() -> None:
    assert egress.needs_web(["WebSearch", "WebFetch"]) is True
    assert egress.needs_web(["WebFetch"]) is True
    assert egress.needs_web(["Read", "Write", "Bash"]) is False


def test_the_container_env_points_every_tool_at_the_proxy() -> None:
    env = egress.proxy_env(web=False)
    for key in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
        assert env[key] == f"http://{egress.ALIAS}:{egress.STRICT_PORT}"
    for key in ("NO_PROXY", "no_proxy"):
        assert set(env[key].split(",")) == {"collector", "localhost", "127.0.0.1"}
    assert env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] == "1"
    assert egress.proxy_env(web=True)["HTTPS_PROXY"] == f"http://{egress.ALIAS}:{egress.WEB_PORT}"
    assert forbidden_keys(env) == []
