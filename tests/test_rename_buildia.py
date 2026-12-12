"""Application Creator から Buildia に名前を変えた（#211、ADR 0061）。

Mac とプロダクトのリポジトリには、古い名前で置いたもの（launchd の登録・キーチェーンの項目・CLI の鍵・
環境変数・ラベル・Issue の印・イメージ・置き場所）が残る。新しい名前が無ければ、古い名前のものを読む・片付ける。
"""

import importlib
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import docker.errors
import pytest

from buildia.adapters import collector, egress, images, keychain
from buildia.client import api
from buildia.core import improvement
from buildia.jobs import launchd as jobs_launchd
from buildia.server import launchd as server_launchd

AGENTS = Path("Library") / "LaunchAgents"


def fake_security(present: dict[str, str]) -> Any:
    def run(args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        service = args[args.index("-s") + 1]
        if service in present:
            return subprocess.CompletedProcess(args, 0, stdout=present[service] + "\n", stderr="")
        return subprocess.CompletedProcess(args, 44, stdout="", stderr="not found")

    return run


def test_the_entry_point_under_the_previous_name_moves_the_watcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """launchd は main を新しくしたあとも `python -m application_creator.jobs watch` を起こす。"""
    calls: list[Any] = []
    monkeypatch.setattr(jobs_launchd, "install", lambda root: calls.append(("install", root)))
    old = importlib.import_module("application_creator.jobs.__main__")
    assert old.main(["watch", "--root", str(tmp_path), "--uv", "/u/uv"]) == 0
    assert calls == [("install", tmp_path.resolve())]


def test_installing_the_watcher_removes_every_previous_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(jobs_launchd, "PLIST", tmp_path / f"{jobs_launchd.LABEL}.plist")
    olds = {label: tmp_path / f"{label}.plist" for label in ("dev.application-creator.jobs", "dev.baton.jobs")}
    monkeypatch.setattr(jobs_launchd, "OLD_PLISTS", olds)
    for plist in olds.values():
        plist.write_bytes(b"old")
    monkeypatch.setattr(shutil, "which", lambda name: "/u/uv")
    calls: list[list[str]] = []
    monkeypatch.setattr(subprocess, "run", lambda args, **_: calls.append(args))
    jobs_launchd.install(tmp_path)
    assert jobs_launchd.LABEL == "dev.buildia.jobs"
    assert not any(p.exists() for p in olds.values())
    assert calls[0][1] == "bootstrap"
    assert sorted(c[-1].rsplit("/", 1)[-1] for c in calls[1:]) == ["dev.application-creator.jobs", "dev.baton.jobs"]


def test_installing_the_server_removes_the_one_under_the_previous_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(server_launchd, "PLIST", tmp_path / f"{server_launchd.LABEL}.plist")
    olds = (tmp_path / "dev.application-creator.server.plist", tmp_path / "dev.baton.server.plist")
    monkeypatch.setattr(server_launchd, "OLD_PLISTS", olds)
    for plist in olds:
        plist.write_bytes(b"old")
    monkeypatch.setattr(subprocess, "run", lambda args, **_: None)
    monkeypatch.setattr(server_launchd, "port_in_use", lambda port: False)
    server_launchd.install(tmp_path / "home", 8765)
    assert server_launchd.LABEL == "dev.buildia.server"
    assert not any(p.exists() for p in olds)


@pytest.mark.parametrize(
    ("service", "old"),
    [
        (keychain.CLAUDE_TOKEN_SERVICE, "application-creator-claude-oauth"),
        (keychain.GITHUB_PAT_SERVICE, "application-creator-github-pat"),
        (keychain.CLAUDE_TOKEN_SERVICE, "baton-claude-oauth"),
        ("buildia-cloud-routine", "application-creator-cloud-routine"),
    ],
)
def test_the_keychain_item_under_a_previous_name_is_read(
    service: str, old: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(subprocess, "run", fake_security({old: "secret"}))
    assert service.startswith("buildia-")
    assert keychain.read_secret(service) == "secret"


def test_the_client_reads_the_key_and_url_under_the_previous_names(monkeypatch: pytest.MonkeyPatch) -> None:
    env = {"APPLICATION_CREATOR_URL": "http://127.0.0.1:9999", "APPLICATION_CREATOR_KEY": "k"}
    monkeypatch.setattr(api, "key_from_keychain", lambda entry: None)
    client = api.Client.from_env("cli", env)
    assert str(client.http.base_url).startswith("http://127.0.0.1:9999")
    assert client.http.headers["Authorization"] == "Bearer k"


def test_the_client_reads_the_keychain_key_under_the_previous_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", fake_security({"application-creator": "k"}))
    assert api.key_from_keychain("cli") == "k"


def test_issues_labelled_or_marked_with_the_previous_name_are_signals() -> None:
    assert improvement.SIGNAL_LABEL == "buildia"
    assert "application-creator" in improvement.SIGNAL_LABELS
    assert improvement.slo_of("<!-- application-creator-slo: api-latency -->") == "api-latency"
    assert improvement.eval_of("<!-- application-creator-eval: b,a -->") == ["a", "b"]
    assert improvement.slo_of("<!-- buildia-slo: api-latency -->") == "api-latency"


def test_images_under_the_previous_name_are_cleaned_up() -> None:
    names = ["application-creator-agent:old", "buildia-agent:new", "baton-agent:x", "python:3.12"]
    assert images.stale_buildia_images(names, keep={"buildia-agent:new"}) == [
        "application-creator-agent:old",
        "baton-agent:x",
    ]


def test_documents_point_at_the_renamed_repository() -> None:
    """リポジトリを hrt-0522/buildia に変える。決める前の記録（ADR・ふりかえり）は、そのときの事実なので残す。"""
    root = Path(__file__).resolve().parent.parent
    paths = [root / "CLAUDE.md", *(root / "docs").glob("*.md"), *(root / "tools").glob("try_*.py")]
    for path in paths:
        if path.name == "postmortems.md":
            continue
        assert "hrt-0522/application-creator" not in path.read_text(encoding="utf-8").lower(), path


def _docker_with(names: dict[str, MagicMock]) -> MagicMock:
    client = MagicMock()
    client.networks.list.return_value = []

    def get(name: str) -> MagicMock:
        if name in names:
            return names[name]
        raise docker.errors.NotFound("無い")

    client.containers.get.side_effect = get
    return client


def test_the_collector_under_the_previous_name_is_removed_so_its_port_is_free(tmp_path: Path) -> None:
    """前の名前の Collector が残ると、Mac の側の受け口（14318）を取り合って、新しい方が起きない。"""
    old = MagicMock()
    client = _docker_with({"application-creator-collector": old})
    collector.ensure(tmp_path, client=client)
    old.remove.assert_called_once_with(force=True)
    client.containers.run.assert_called_once()


def test_the_egress_proxy_under_the_previous_name_is_removed() -> None:
    """前の名前のプロキシが残ると、古いイメージをつかんだままになり、片付けで消せない。"""
    old = MagicMock()
    client = _docker_with({"application-creator-egress": old})
    egress.ensure("buildia-agent:new", client=client)
    old.remove.assert_called_once_with(force=True)
