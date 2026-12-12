"""回り続けない仕組み（M9、基本設計書 11.5 節）。

2026-11-26 に、Dependabot の PR と直しで CI が回り続け、Mac のディスクも満杯になって、常駐を止めた。
- 1 日の上限：24 時間に自動で始める改善項目と Dependabot のマージの数を数え、届いたら手を付けずに残す
- Dependabot の PR を扱わないプロダクト（取り込んだリポジトリの既定）
- リポジトリが消えたら（404）、そのプロダクトを止める
"""

import time
from pathlib import Path

from application_creator.adapters.state import StateStore
from application_creator.core.errors import RepoGoneError
from application_creator.core.products import ProductInfo
from application_creator.runner.loop import Runner
from tests.helpers import InlineChecker, make_origin
from tests.runner.test_dependabot import FILES, BotForge, make_dependency
from tests.runner.test_improvement import SignalForge

BUMPED = {f"vendor/v{n}.py": "VERSION = 1\n" for n in (1, 2, 3)}


def bump(forge: BotForge, n: int) -> int:
    """Dependabot の PR。それぞれ別のファイルを変える（続けてマージしてもぶつからない）。"""
    return forge.open_dependabot(f"dependabot/pip/v{n}-2", {f"vendor/v{n}.py": "VERSION = 2\n"})


def bot_runner(tmp_path: Path, **kw: object) -> tuple[Runner, BotForge]:
    origin, repo = make_origin(tmp_path, {**FILES, **BUMPED})
    forge = BotForge(origin, "python -m pytest -q")
    forge.pending_polls = 0
    home = tmp_path / "home"
    runner = Runner(
        store=StateStore(home / "state.db"),
        repo=repo,
        home=home,
        executor=InlineChecker(),
        forge=forge,
        poll_s=0.01,
        make_dependency=make_dependency,
        **kw,  # type: ignore[arg-type]
    )
    return runner, forge


def test_the_daily_limit_leaves_the_rest_untouched(tmp_path: Path) -> None:
    r, forge = bot_runner(tmp_path, daily_limit=2)
    prs = [bump(forge, n) for n in (1, 2, 3)]
    r.take_signals(force=True)
    merged = [pr for pr in prs if forge.prs[pr]["merged"]]
    assert len(merged) == 2
    rest = next(pr for pr in prs if pr not in merged)
    assert r.store.improvement(rest) is None  # 手を付けていない。空いたら拾う
    r.take_signals(force=True)
    assert forge.prs[rest]["merged"] is False


def test_the_limit_counts_only_the_last_24_hours(tmp_path: Path) -> None:
    """数えるのは直近の窓（既定は 24 時間）の分だけ。窓を短くして確かめる。"""
    r, forge = bot_runner(tmp_path, daily_limit=1, daily_window_s=0.5)
    first, second = bump(forge, 1), bump(forge, 2)
    r.take_signals(force=True)
    assert [forge.prs[p]["merged"] for p in (first, second)] == [True, False]
    r.take_signals(force=True)
    assert forge.prs[second]["merged"] is False
    time.sleep(0.6)
    for _ in range(3):  # 作り物の CI は、1 回目は「動いている途中」と答えることがある
        r.take_signals(force=True)
    assert forge.prs[second]["merged"] is True


def test_new_issues_count_toward_the_limit(tmp_path: Path) -> None:
    project = '{"test_command": "true", "format_command": "true"}'
    origin, repo = make_origin(tmp_path, {"docs/baton/project.json": project, "a.txt": "a"})
    forge = SignalForge(origin, "true")
    home = tmp_path / "home"
    r = Runner(
        store=StateStore(home / "state.db"), repo=repo, home=home, executor=InlineChecker(), forge=forge, daily_limit=1
    )
    one = forge.open_signal("一つ目を直す", body="ボタンが動かない")
    two = forge.open_signal("二つ目を直す", body="色がおかしい")
    r.take_signals(force=True)
    assert r.store.improvement(one) is not None
    assert r.store.improvement(two) is None


def test_dependabot_prs_are_left_alone_when_turned_off(tmp_path: Path) -> None:
    r, forge = bot_runner(tmp_path, take_dependabot=False)
    pr = bump(forge, 1)
    r.take_signals(force=True)
    assert forge.prs[pr]["merged"] is False
    assert r.store.improvement(pr) is None


class GoneForge(BotForge):
    def signals(self) -> list[dict[str, object]]:
        raise RepoGoneError("GET /repos/o/gone/issues：404 Not Found")


def test_a_deleted_repository_stops_the_product(tmp_path: Path) -> None:
    gone: list[str] = []
    origin, repo = make_origin(tmp_path, FILES)
    forge = GoneForge(origin, "true")
    home = tmp_path / "home"
    r = Runner(
        store=StateStore(home / "state.db"),
        repo=repo,
        home=home,
        executor=InlineChecker(),
        forge=forge,
        on_repo_gone=gone.append,
    )
    r.take_signals(force=True)
    assert r.stop.is_set()
    assert len(gone) == 1
    assert "404" in gone[0]


def test_settings_changed_through_the_api_are_read_before_each_look(tmp_path: Path) -> None:
    """人が API で変えた設定（product.json。#174）は、ランナーを起こし直さなくても、次に入口を見るときに効く。"""
    settings = {"info": ProductInfo(name="demo", title="t", repo_url=None, created_at=1, dependabot=False)}
    r, forge = bot_runner(tmp_path, take_dependabot=True, reload_settings=lambda: settings["info"])
    pr = bump(forge, 1)
    r.take_signals(force=True)
    assert forge.prs[pr]["merged"] is False  # 読み直した設定では扱わない
    settings["info"] = settings["info"].model_copy(update={"dependabot": True})
    for _ in range(3):  # 作り物の CI は、1 回目は「動いている途中」と答えることがある
        r.take_signals(force=True)
    assert forge.prs[pr]["merged"] is True
