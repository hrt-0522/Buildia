"""常駐の設置（M8、tools/try_service.py）：既存のプロダクトを、動かしたときの場所のまま登録する。"""

import subprocess
from pathlib import Path

import try_delete_repos
import try_service

from buildia.adapters import products
from buildia.core.products import ProductInfo
from buildia.server import launchd
from buildia.server.keys import KeyStore
from tests.helpers import make_repo


def test_an_existing_product_is_registered_in_place(tmp_path: Path) -> None:
    old = tmp_path / "runs" / "products" / "lightcycle-game"
    repo = make_repo(old / "lightcycle-game")
    subprocess.run(["git", "remote", "add", "origin", "https://github.com/o/lightcycle-game.git"], cwd=repo, check=True)
    (old / "home").mkdir()
    (old / "home" / "state.db").write_text("x")
    root = tmp_path / "root"
    try_service.import_product(root, old, "光のバイクのネット対戦")
    [info] = products.listed(root)
    assert (info.name, info.title, info.repo_url) == (
        "lightcycle-game",
        "光のバイクのネット対戦",
        "https://github.com/o/lightcycle-game",
    )
    # 作業ツリーは絶対の道で元のリポジトリを指すので、動かさずにつなぐ
    assert products.home_of(root, "lightcycle-game").resolve() == (old / "home").resolve()
    assert products.repo_of(root, "lightcycle-game").resolve() == repo.resolve()
    try_service.import_product(root, old, "光のバイクのネット対戦")  # 2 回目は何もしない
    assert len(products.listed(root)) == 1


def test_a_busy_port_is_skipped(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """M8-try-1：8765 をほかのもの（人が手で起こした Buildia など）が使っていて、設置が止まった。

    空いているポートを使う。
    """
    busy = {8765, 8766}
    monkeypatch.setattr(launchd, "port_in_use", lambda port: port in busy)
    monkeypatch.setattr(try_service, "health_of", lambda port: {"ok": True, "home": "/other"})
    assert try_service.choose_port(Path("/r")) == 8767


def test_our_own_server_keeps_its_port(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(launchd, "port_in_use", lambda port: True)
    mine = {"ok": True, "instance": launchd.instance_of(Path("/r"))}
    monkeypatch.setattr(try_service, "health_of", lambda port: mine if port == 8766 else None)
    assert try_service.choose_port(Path("/r")) == 8766


def test_the_server_of_the_previous_version_is_also_ours(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """前の版のサーバー（/api/health がパスを返す）が動いていても、同じポートに置き直す。"""
    monkeypatch.setattr(launchd, "port_in_use", lambda port: True)
    monkeypatch.setattr(try_service, "health_of", lambda port: {"ok": True, "home": "/r"} if port == 8767 else None)
    assert try_service.choose_port(Path("/r")) == 8767


def test_the_service_can_be_stopped(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """M8-try-3 のあと、Mac のディスクがいっぱいなのに、常駐が改善項目を動かし続けた。受け口から止める。"""
    calls: list[str] = []
    monkeypatch.setattr(launchd, "uninstall", lambda: calls.append("uninstall"))
    monkeypatch.setattr(try_service, "stop_old_fleet", lambda root: calls.append(f"stop {root}"))
    assert try_service.main(["--root", str(tmp_path), "--stop"]) == 0
    assert calls == ["uninstall", f"stop {tmp_path.resolve()}"]


def test_the_existing_app_is_one_that_is_registered() -> None:
    """2026-12-11：lightcycle-game は登録から外していたのに、確かめがその名前を決め打ちして 404 で止まった。"""
    listed = [{"name": "todo"}, {"name": "new-one"}]
    assert try_service.existing_product(listed, "new-one") == "todo"
    assert try_service.existing_product([{"name": "new-one"}], "new-one") is None


def test_the_fleet_wait_covers_building_the_role_image() -> None:
    """2026-12-11：役のイメージを作り直している間に、fleet を待つ 180 秒を過ぎて止まった。"""
    assert try_service.FLEET_WAIT_S >= 15 * 60


def test_the_login_url_follows_the_port(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """2026-12-11：2 回目の設置でポートが 8766 → 8767 に変わり、login.txt の URL が古いままだった。"""
    monkeypatch.setattr(try_service, "OUT", tmp_path / "out")
    monkeypatch.setattr(try_service, "ROOT", tmp_path)
    (tmp_path / "out").mkdir()
    root = tmp_path / "root"
    try_service.screen_login(root, 8766)
    first = (tmp_path / "out" / "login.txt").read_text(encoding="utf-8")
    assert first.startswith("http://127.0.0.1:8766/login#")
    try_service.screen_login(root, 8767)
    second = (tmp_path / "out" / "login.txt").read_text(encoding="utf-8")
    assert second == first.replace(":8766/", ":8767/")  # 同じ鍵のまま、ポートだけ直す
    assert (tmp_path / "out" / "login.txt").stat().st_mode & 0o777 == 0o600
    assert len([k for k in KeyStore(root).listed() if k.entry == "screen"]) == 1


def test_our_own_server_keeps_its_port_even_if_an_earlier_port_is_free(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """2026-12-11：自分が 8767 で動いていたのに、手前の 8766 が空いていたので移り、画面の URL が変わった。"""
    mine = {"ok": True, "instance": launchd.instance_of(Path("/r"))}
    monkeypatch.setattr(launchd, "port_in_use", lambda port: port in {8765, 8767})
    monkeypatch.setattr(try_service, "health_of", lambda port: mine if port == 8767 else {"ok": True})
    assert try_service.choose_port(Path("/r")) == 8767


def test_the_last_port_is_used_again_when_it_is_free(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """常駐を止めていても、前と同じポートが空いていれば、同じ URL のまま使う。"""
    monkeypatch.setattr(try_service, "OUT", tmp_path)
    (tmp_path / "checks.json").write_text('{"url": "http://127.0.0.1:8768"}', encoding="utf-8")
    monkeypatch.setattr(launchd, "port_in_use", lambda port: port == 8765)
    monkeypatch.setattr(try_service, "health_of", lambda port: None)
    assert try_service.choose_port(Path("/r")) == 8768


def test_unused_trial_repositories_are_deleted_keeping_registered_products(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """#223：fleet を止めて試しのアプリを移したあと、登録に無い試しのリポジトリを GitHub から消す。"""
    root = tmp_path / "root"
    for name in ("baton-trial-service-20261213-130505", "textbook"):
        products.register(
            root, ProductInfo(name=name, title=name, repo_url=f"https://github.com/me/{name}", created_at=0)
        )
    seen: dict[str, object] = {}

    def sweep_unused(keep: set[str]) -> dict[str, str]:
        seen["keep"] = keep
        return {"baton-trial-service-20261212-143158": "消した"}

    monkeypatch.setattr(try_delete_repos, "sweep_unused", sweep_unused)
    assert try_service.delete_unused_trial_repos(root) == {"baton-trial-service-20261212-143158": "消した"}
    assert seen["keep"] == {"baton-trial-service-20261213-130505", "textbook"}


def test_a_github_failure_does_not_stop_the_setup(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    def broken(keep: set[str]) -> dict[str, str]:
        raise RuntimeError("GitHub に届かない")

    monkeypatch.setattr(try_delete_repos, "sweep_unused", broken)
    assert try_service.delete_unused_trial_repos(tmp_path) == {"error": "GitHub に届かない"}
