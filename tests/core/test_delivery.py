"""配達の形と Caddy の設定（M23 #250、ADR 0067）。

配達 1 つ＝アプリのコンテナ 1 つ。Caddy 1 つが名前（`<名前>.<ドメイン>`）で道を分ける。
既定で鍵：ブラウザは Basic 認証、プログラム（MCP など）は `Authorization: Bearer <鍵>`。公開は人の操作だけ。
Caddy の設定は、台帳から毎回まるごと作り直す（手で足した道は残らない）。
"""

from typing import Any

import pytest
from pydantic import ValidationError

from buildia.core.delivery import (
    Deployment,
    Ledger,
    Limits,
    app_container,
    caddy_config,
    deployment_name,
    placement_problems,
    url,
)

HASH = "$2a$14$abcdefghijklmnopqrstuuJ0123456789abcdefghijklmnopqrstu"


def dep(name: str = "notes", pr: int | None = None) -> Deployment:
    return Deployment(
        name=name, product="notes", pr=pr, image=f"buildia-app/{name}:abc", port=8000, token="t0k3n", basic_hash=HASH
    )


def app_routes(config: dict[str, Any]) -> list[dict[str, Any]]:
    routes: list[dict[str, Any]] = config["apps"]["http"]["servers"]["apps"]["routes"]
    return routes


def route_for(config: dict[str, Any], host: str) -> dict[str, Any]:
    return next(r for r in app_routes(config) if host in r.get("match", [{}])[0].get("host", []))


def test_names_for_main_and_pull_requests() -> None:
    assert deployment_name("notes", None) == "notes"
    assert deployment_name("notes", 12) == "notes-pr12"


@pytest.mark.parametrize("name", ["Notes", "1notes", "notes_api", "a" * 64, "", "notes.evil"])
def test_a_name_must_be_one_dns_label(name: str) -> None:
    with pytest.raises(ValidationError):
        dep(name)


def test_each_deployment_gets_a_host_route_to_its_container() -> None:
    config = caddy_config([dep("notes"), dep("todo")], domain="apps.localhost")
    route = route_for(config, "notes.apps.localhost")
    proxies = _find(route, "reverse_proxy")
    assert proxies
    assert all(p["upstreams"] == [{"dial": f"{app_container('notes')}:8000"}] for p in proxies)
    assert route_for(config, "todo.apps.localhost")


def test_a_private_deployment_needs_a_key() -> None:
    """Bearer の鍵か Basic 認証のどちらか。どちらでもなければ道の中身（reverse_proxy）に届かない。"""
    route = route_for(caddy_config([dep()], domain="apps.localhost"), "notes.apps.localhost")
    inner = route["handle"][0]["routes"]
    bearer, basic = inner
    assert bearer["match"] == [{"header": {"Authorization": ["Bearer t0k3n"]}}]
    assert bearer["terminal"] is True
    auth = basic["handle"][0]
    assert auth["handler"] == "authentication"
    (account,) = auth["providers"]["http_basic"]["accounts"]
    assert account == {"username": "buildia", "password": HASH}
    assert basic["handle"][1]["handler"] == "reverse_proxy"


def test_the_key_is_not_passed_to_the_app() -> None:
    route = route_for(caddy_config([dep()], domain="apps.localhost"), "notes.apps.localhost")
    for proxy in _find(route, "reverse_proxy"):
        assert "Authorization" in proxy["headers"]["request"]["delete"]


def test_a_public_deployment_has_no_key() -> None:
    public = dep().model_copy(update={"public": True})
    route = route_for(caddy_config([public], domain="apps.localhost"), "notes.apps.localhost")
    assert not _find(route, "authentication")
    assert _find(route, "reverse_proxy")


def test_unknown_hosts_get_404_and_there_is_no_open_route() -> None:
    config = caddy_config([dep()], domain="apps.localhost")
    routes = app_routes(config)
    last = routes[-1]
    assert "match" not in last
    assert last["handle"] == [{"handler": "static_response", "status_code": 404, "body": "そのアプリはありません"}]
    # 鍵の無い reverse_proxy は、公開にした配達の道だけ
    for r in routes[:-1]:
        assert _find(r, "authentication")


def test_caddy_listens_on_http_and_keeps_the_admin_inside() -> None:
    config = caddy_config([], domain="apps.localhost")
    assert config["admin"] == {"listen": "localhost:2019"}
    server = config["apps"]["http"]["servers"]["apps"]
    assert server["listen"] == [":80"]
    assert server["automatic_https"] == {"disable": True}


def test_the_url_of_a_deployment() -> None:
    assert url("notes", "apps.localhost", 8780) == "http://notes.apps.localhost:8780"
    assert url("notes", "apps.example.com", 443, https=True) == "https://notes.apps.example.com"


def test_limits_on_how_many_apps() -> None:
    ledger = Ledger(deployments=[dep("a"), dep("b")])
    assert placement_problems(ledger, dep("c"), Limits(max_apps=3)) == []
    assert placement_problems(ledger, dep("c"), Limits(max_apps=2))
    # 同じ名前は置き換えなので、数に入れない
    assert placement_problems(ledger, dep("b"), Limits(max_apps=2)) == []


def test_the_ledger_replaces_by_name() -> None:
    ledger = Ledger(deployments=[dep("a"), dep("b")])
    newer = dep("b").model_copy(update={"image": "buildia-app/b:new"})
    replaced = ledger.put(newer)
    assert [d.image for d in replaced.deployments] == ["buildia-app/a:abc", "buildia-app/b:new"]
    assert [d.name for d in replaced.remove("a").deployments] == ["b"]


def test_the_limits_have_safe_defaults() -> None:
    limits = Limits()
    assert 0 < limits.memory_mb <= 512
    assert 0 < limits.cpus <= 1
    assert limits.max_apps >= 1


def _find(node: object, handler: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(node, dict):
        if node.get("handler") == handler:
            found.append(node)
        for value in node.values():
            found += _find(value, handler)
    elif isinstance(node, list):
        for value in node:
            found += _find(value, handler)
    return found
