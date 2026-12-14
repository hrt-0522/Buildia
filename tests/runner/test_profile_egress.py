"""型ごとの通信先（#240）：本物の役のプロキシは、型が要る通信先も通す。"""

from typing import Any

import pytest

from buildia.adapters import egress
from buildia.runner import __main__ as main


def test_the_proxy_allows_the_profiles_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def ensure(image: str, extra_hosts: tuple[str, ...] = ()) -> str:
        seen["hosts"] = extra_hosts
        return "net"

    monkeypatch.setattr(egress, "ensure", ensure)
    monkeypatch.setattr(main, "egress_hosts", lambda: ("crates.io",))
    monkeypatch.setenv("BUILDIA_EGRESS_ALLOW", "example.org")
    assert main.start_egress("img") == "net"
    assert seen["hosts"] == ("example.org", "crates.io")
