"""残す期間（#204、ADR 0107）。受け口の見張りが 6 時間ごとに片付ける。

- 実行ごとのログ：60 日で消す（実行の一覧の DB の行は残す）
- サーバー・ランナーのログ：10MB で回し、古いものは 5 つまで
- 観測の記録：回したファイルを 1 年で消す（今書いているファイルは消さない）
- 消したアプリ（removed/<日付>/）：30 日で消す
- 試しの記録（runs/M<段>-try…）：同じ試しの最新 3 つだけ残す
"""

import os
from pathlib import Path

from application_creator.jobs import retention as r

DAY = 86400.0
NOW = 1_800_000_000.0


def touch(path: Path, age_days: float, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    at = NOW - age_days * DAY
    os.utime(path, (at, at))
    return path


def test_run_logs_older_than_60_days_are_deleted(tmp_path: Path) -> None:
    runs = tmp_path / "products" / "app" / "home" / "runs"
    touch(runs / "T1-impl" / "container.log", 61)
    touch(runs / "T1-impl" / "record.json", 61)
    touch(runs / "T2-impl" / "container.log", 59)
    touch(runs / "T3-impl" / "container.log", 90)
    touch(runs / "T3-impl" / "messages.jsonl", 10)  # 中の 1 つでも新しければ残す
    db = touch(tmp_path / "products" / "app" / "home" / "state.db", 400)
    report = r.tidy(tmp_path, tmp_path / "checkout", now=NOW)
    assert not (runs / "T1-impl").exists()
    assert (runs / "T2-impl").exists()
    assert (runs / "T3-impl").exists()
    assert db.exists()  # 実行の一覧（DB）は残す
    assert report["run_logs"] == ["products/app/home/runs/T1-impl"]


def test_big_logs_are_rotated_and_only_five_old_ones_are_kept(tmp_path: Path) -> None:
    log = tmp_path / "server.log"
    for i in range(1, 6):
        touch(tmp_path / f"server.log.{i}", 1, f"old {i}")
    log.write_bytes(b"a" * (r.LOG_MAX_BYTES + 1))
    small = touch(tmp_path / "products" / "app" / "home" / "runner.log", 1, "small")
    report = r.tidy(tmp_path, tmp_path / "checkout", now=NOW)
    assert log.exists()
    assert log.stat().st_size == 0  # 書いているプロセスはそのまま書き続けられる（中身だけ空に）
    assert (tmp_path / "server.log.1").stat().st_size == r.LOG_MAX_BYTES + 1
    assert (tmp_path / "server.log.2").read_text(encoding="utf-8") == "old 1"
    assert (tmp_path / "server.log.5").read_text(encoding="utf-8") == "old 4"
    assert not (tmp_path / "server.log.6").exists()  # 一番古い "old 5" は消えた
    assert small.read_text(encoding="utf-8") == "small"
    assert report["rotated"] == ["server.log"]


def test_rotated_telemetry_older_than_a_year_is_deleted(tmp_path: Path) -> None:
    folder = tmp_path / "telemetry"
    old = touch(folder / "metrics-2025-01-01T00-00-00.000.jsonl", 366)
    young = touch(folder / "logs-2026-01-01T00-00-00.000.jsonl", 300)
    current = touch(folder / "traces.jsonl", 500)  # 今書いているファイルは、古くても消さない
    other = touch(folder / "collector.yaml", 999)
    r.tidy(tmp_path, tmp_path / "checkout", now=NOW)
    assert not old.exists()
    assert young.exists()
    assert current.exists()
    assert other.exists()


def test_removed_apps_are_deleted_after_30_days(tmp_path: Path) -> None:
    old = touch(tmp_path / "removed" / "20261001" / "trial" / "product.json", 0)
    young = touch(tmp_path / "removed" / "20261201" / "trial" / "product.json", 0)
    odd = touch(tmp_path / "removed" / "keep-me" / "x", 0)  # 日付でない名前には触らない
    now = 1_797_033_600.0  # 2026-12-12 00:00 UTC
    report = r.tidy(tmp_path, tmp_path / "checkout", now=now)
    assert not old.exists()
    assert young.exists()
    assert odd.exists()
    assert report["removed"] == ["removed/20261001"]


def test_only_the_newest_three_records_of_each_trial_are_kept(tmp_path: Path) -> None:
    runs = tmp_path / "checkout" / "runs"
    for i, name in enumerate(["M5-try", "M5-try-2", "M5-try-3", "M5-try-4", "M6-try", "M8-try"]):
        touch(runs / name / "checks.json", 100 - i)
    touch(runs / "products" / "seed" / "x", 300)  # 試しの記録でないものには触らない
    report = r.tidy(tmp_path / "home", tmp_path / "checkout", now=NOW)
    assert not (runs / "M5-try").exists()  # M5 の 4 つのうち一番古い
    assert all((runs / n).exists() for n in ["M5-try-2", "M5-try-3", "M5-try-4", "M6-try", "M8-try", "products"])
    assert report["trial_records"] == ["runs/M5-try"]


def test_nothing_outside_the_two_folders_is_touched_and_missing_folders_are_fine(tmp_path: Path) -> None:
    outside = touch(tmp_path / "outside" / "runs" / "M5-try" / "x", 999)
    report = r.tidy(tmp_path / "no-home", tmp_path / "no-checkout", now=NOW)
    assert outside.exists()
    assert report == {"run_logs": [], "rotated": [], "telemetry": [], "removed": [], "trial_records": []}


def test_old_trial_apps_are_moved_to_removed(tmp_path: Path) -> None:
    """常駐を作り直すとき（try_service.py、fleet を止めている間）に、試しのアプリの古いものを removed/ へ移す。"""
    names = [f"baton-trial-service-2026121{i}-000000" for i in range(5)]
    for name in names:
        touch(tmp_path / "products" / name / "product.json", 0)
    mine = touch(tmp_path / "products" / "my-real-app" / "product.json", 0)
    moved = r.retire_trial_apps(tmp_path, keep=2, now=1_797_033_600.0)
    assert moved == names[:3]
    assert sorted(p.name for p in (tmp_path / "products").iterdir()) == sorted([*names[3:], "my-real-app"])
    assert (tmp_path / "removed" / "20261212" / names[0] / "product.json").exists()
    assert mine.exists()
