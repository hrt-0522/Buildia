"""通信を絞ることの確かめ（tools/try_egress.py）の合否の付け方。"""

from try_egress import judge

GOOD: dict[str, object] = {
    "direct_ip": False,
    "direct_name": False,
    "strict_api": "HTTP/1.1 200 Connection Established",
    "strict_pypi": "HTTP/1.1 200 Connection Established",
    "strict_other": "HTTP/1.1 403 Forbidden",
    "strict_port": "HTTP/1.1 403 Forbidden",
    "web_other": "HTTP/1.1 200 Connection Established",
    "web_port": "HTTP/1.1 403 Forbidden",
    "web_metadata": "HTTP/1.1 403 Forbidden",
}


def test_a_closed_network_passes() -> None:
    assert all(judge(GOOD).values())


def test_a_direct_way_out_fails() -> None:
    checks = judge(GOOD | {"direct_ip": True})
    assert [label for label, ok in checks.items() if not ok] == ["外のアドレスへ直接つながらない"]


def test_a_missing_proxy_fails() -> None:
    assert not all(judge(GOOD | {"strict_api": "no proxy"}).values())
