"""受け口の見張りの片付け：手が空いているときに、作り直せるキャッシュを定期的に消す。

8GB の Mac では、役のイメージを作り直すたびにビルドのキャッシュがたまり、uv のキャッシュも 18GB にふくらんだ。
消すのは作り直せるものだけ（Docker の名前の無い層・古いビルドのキャッシュ・uv のキャッシュ）。
uv のキャッシュは、Claude のデスクトップアプリが動いているあいだは消さない（アプリがそこにある道具を使う）。
"""

import json
import os
from pathlib import Path

from application_creator.jobs.housekeeping import INTERVAL_S, RETRY_S, Housekeeper
from application_creator.jobs.watcher import Watcher


class FakeMac:
    """コマンドを覚えるだけの Mac。running に入れた名前の pgrep は「動いている」と答える。"""

    def __init__(self, running: set[str] | None = None) -> None:
        self.running = running or set()
        self.calls: list[list[str]] = []

    def __call__(self, command: list[str]) -> tuple[int, str]:
        self.calls.append(command)
        if command[0] == "pgrep":
            return (0, "123") if command[-1] in self.running else (1, "")
        if command[:3] == ["uv", "cache", "dir"]:
            return 0, "/nowhere/uv-cache"
        return 0, "ok"


def keeper(root: Path, mac: FakeMac, now: float = 1_000_000.0) -> Housekeeper:
    return Housekeeper(root, uv="uv", run=mac, clock=lambda: now)


def test_cleans_only_rebuildable_caches_and_records_what_it_did(tmp_path: Path) -> None:
    mac = FakeMac()
    report = keeper(tmp_path, mac).run()

    assert ["docker", "image", "prune", "-f"] in mac.calls  # 名前の無い層だけ。名前のあるイメージは消さない
    assert ["docker", "builder", "prune", "-af", "--filter", "until=24h"] in mac.calls
    assert ["colima", "ssh", "--", "sudo", "fstrim", "-a"] in mac.calls
    assert ["uv", "cache", "clean"] in mac.calls
    assert not any("rmi" in c or "volume" in c or "system" in c for c in mac.calls)  # イメージとデータには触らない
    assert report["uv_cache"] == "cleaned"
    saved = json.loads((tmp_path / "runs" / "jobs" / "housekeeping.json").read_text("utf-8"))
    assert saved["at"] == 1_000_000.0
    assert "mac_free_gb_before" in saved
    assert "mac_free_gb_after" in saved


def test_keeps_the_uv_cache_while_the_claude_app_is_running(tmp_path: Path) -> None:
    mac = FakeMac(running={"Claude.app/Contents/MacOS/Claude"})
    report = keeper(tmp_path, mac).run()

    assert ["uv", "cache", "clean"] not in mac.calls
    assert "Claude" in str(report["uv_cache"])
    assert ["docker", "builder", "prune", "-af", "--filter", "until=24h"] in mac.calls  # Docker の片付けはする


def test_keeps_the_uv_cache_while_uv_is_running(tmp_path: Path) -> None:
    mac = FakeMac(running={"uv"})
    report = keeper(tmp_path, mac).run()

    assert ["uv", "cache", "clean"] not in mac.calls
    assert "uv" in str(report["uv_cache"])


def test_missing_tools_do_not_stop_the_cleanup(tmp_path: Path) -> None:
    def no_docker(command: list[str]) -> tuple[int, str]:
        if command[0] in {"docker", "colima"}:
            raise FileNotFoundError(command[0])
        return FakeMac()(command)

    report = Housekeeper(tmp_path, run=no_docker, clock=lambda: 5.0).run()
    assert report["uv_cache"] == "cleaned"


def test_runs_again_only_after_the_interval(tmp_path: Path) -> None:
    mac = FakeMac()
    assert keeper(tmp_path, mac, now=1_000_000.0).due()  # 一度も片付けていない
    keeper(tmp_path, mac, now=1_000_000.0).run()
    assert not keeper(tmp_path, mac, now=1_000_000.0 + INTERVAL_S - 1).due()
    assert keeper(tmp_path, mac, now=1_000_000.0 + INTERVAL_S).due()


def test_tries_the_uv_cache_again_soon_when_it_was_skipped(tmp_path: Path) -> None:
    """アプリはたいてい開いているので、閉じている間を逃さないように早めにまた見る。"""
    keeper(tmp_path, FakeMac(running={"Claude.app/Contents/MacOS/Claude"}), now=1_000_000.0).run()
    assert not keeper(tmp_path, FakeMac(), now=1_000_000.0 + RETRY_S - 1).due()
    assert keeper(tmp_path, FakeMac(), now=1_000_000.0 + RETRY_S).due()


def test_the_watcher_cleans_up_when_idle_but_never_before_a_waiting_job(tmp_path: Path) -> None:
    mac = FakeMac()
    root = tmp_path / "application_creator"
    (root / "tools").mkdir(parents=True)
    (root / "tools" / "try_echo.py").write_text("print('動いた')\n", encoding="utf-8")
    fake_uv = tmp_path / "uv"
    fake_uv.write_text('#!/bin/sh\nif [ "$1" = run ]; then shift; exec "$@"; fi\n')
    fake_uv.chmod(0o755)
    w = Watcher(root, uv=str(fake_uv), restart=lambda: None, housekeeper=keeper(root, mac))

    jobs = root / "runs" / "jobs"
    jobs.mkdir(parents=True)
    (jobs / "a.json").write_text(json.dumps({"kind": "try", "script": "try_echo.py"}), encoding="utf-8")
    assert w.step() == "a"  # 依頼が先
    assert mac.calls == []
    assert w.step() == "housekeeping"  # 手が空いたら片付ける
    assert ["uv", "cache", "clean"] in mac.calls
    assert w.step() is None  # 決まった時間が過ぎるまで、もうしない


def test_old_records_are_tidied_with_the_caches(tmp_path: Path) -> None:
    """残す期間を過ぎた記録も、同じ片付けで消す（#204）。結果は housekeeping.json の retention。"""
    home = tmp_path / "home"
    old = home / "products" / "app" / "home" / "runs" / "T1-impl" / "container.log"
    old.parent.mkdir(parents=True)
    old.write_text("x", encoding="utf-8")
    os.utime(old, (0, 0))
    report = Housekeeper(tmp_path, uv="uv", run=FakeMac(), clock=lambda: 1_000_000_000.0, home=home).run()
    assert not old.parent.exists()
    assert report["retention"]["run_logs"] == ["products/app/home/runs/T1-impl"]  # type: ignore[index]
    saved = json.loads((tmp_path / "runs" / "jobs" / "housekeeping.json").read_text(encoding="utf-8"))
    assert saved["retention"]["run_logs"] == ["products/app/home/runs/T1-impl"]


def test_without_a_home_records_are_not_touched(tmp_path: Path) -> None:
    report = keeper(tmp_path, FakeMac()).run()
    assert report["retention"] == {"skipped": "置き場所が無い"}
