"""Baton から Application Creator に名前を変えた（今は Buildia）。
Mac の受け口は、古い名前のまま launchd に置かれている。

main を新しくすると、見張りは終わって launchd に起こし直される。そのとき launchd が動かすのは古い
`python -m baton.jobs watch`。これが落ちると、Mac に頼む道がなくなり、人にコマンドを打ってもらうしかない。
そこで古い入口は、見張りを新しい名前で置き直し、古い名前の登録を外す。
"""

import importlib
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from buildia.jobs import launchd


def test_old_entry_point_moves_the_watcher_to_the_new_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []
    monkeypatch.setattr(launchd, "install", lambda root: calls.append(("install", root)))
    old = importlib.import_module("baton.jobs.__main__")
    assert old.main(["watch", "--root", str(tmp_path), "--uv", "/u/uv"]) == 0
    assert calls == [("install", tmp_path.resolve())]


def test_install_puts_the_new_watcher_first_and_removes_the_old_one_last(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """古い登録を外すと、古い見張り（いまこれを動かしているもの）が止まる。だから新しい見張りを先に起こす。"""
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(launchd, "PLIST", tmp_path / "agents" / f"{launchd.LABEL}.plist")
    old_plist = tmp_path / "agents" / "dev.baton.jobs.plist"
    monkeypatch.setattr(launchd, "OLD_PLISTS", {"dev.baton.jobs": old_plist})
    old_plist.parent.mkdir()
    old_plist.write_bytes(b"old")
    monkeypatch.setattr(shutil, "which", lambda name: "/u/uv")
    calls: list[list[str]] = []
    monkeypatch.setattr(subprocess, "run", lambda args, **_: calls.append(args))
    launchd.install(tmp_path)
    assert launchd.PLIST.exists()
    assert not old_plist.exists()
    assert [c[1] for c in calls] == ["bootstrap", "bootout"]
    assert calls[-1][-1].endswith("/dev.baton.jobs")
