"""残す期間（#204、ADR 0107）。受け口の見張りが、手が空いたときの片付け（housekeeping.py）で動かす。

人が決めた期間（2026-12-12）：
- 実行の一覧（状態の DB の行）：ずっと残す。ここでは触らない
- 実行ごとのログ（`products/<名前>/home/runs/<実行の ID>/`）：60 日で消す（中の一番新しいファイルの時刻で数える）
- サーバー・ランナーのログ：10MB で回し、古いものは 5 つまで（`<名前>.1` が一番新しい）。
  書いているプロセスがそのまま書き続けられるよう、写してから中身を空にする（copytruncate）
- 観測の記録：回したファイル（`<種類>-<時刻>.jsonl`）を 1 年で消す。今書いているファイルは消さない
- 消したアプリ（`removed/<YYYYMMDD>/`）：30 日で消す
- 試しの記録（Application Creator の写しの `runs/M<段>-try…`）：同じ試しの最新 3 つだけ残す
- 試しのアプリ（`products/baton-trial-service-…`）：最新 3 つだけ残し、古いものを `removed/<今日>/` に移す。
  fleet が動いている間は動かせないので、常駐を作り直すとき（tools/try_service.py）に呼ぶ。GitHub のリポジトリは消さない

消すのは、渡された 2 つの置き場所（アプリの置き場所 home と、Application Creator の写し checkout）の中だけ。
"""

import calendar
import re
import shutil
import time
from pathlib import Path

RUN_LOG_DAYS = 60
LOG_MAX_BYTES = 10 * 1024 * 1024
LOG_KEEP = 5
TELEMETRY_DAYS = 365
REMOVED_DAYS = 30
TRIAL_KEEP = 3
DAY = 86400.0

ROOT_LOGS = ("server.log", "fleet.log", "runner-stdout.log")
ROTATED_TELEMETRY = re.compile(r"^(traces|metrics|logs)-.+\.jsonl$")
TRIAL_RECORD = re.compile(r"^(M\d+-try)(-\d+)?$")
TRIAL_APP = re.compile(r"^baton-trial-service-\d{8}-\d{6}$")
DATED = re.compile(r"^\d{8}$")


def _newest(folder: Path) -> float:
    """フォルダの中の一番新しいファイルの時刻（ファイルが無ければフォルダ自身）。"""
    times = [p.stat().st_mtime for p in folder.rglob("*") if p.is_file()]
    return max(times, default=folder.stat().st_mtime)


def _rel(path: Path, base: Path) -> str:
    return path.relative_to(base).as_posix()


def _run_logs(home: Path, now: float) -> list[str]:
    out = []
    for runs in sorted(home.glob("products/*/home/runs")):
        for run in sorted(p for p in runs.iterdir() if p.is_dir()):
            if now - _newest(run) > RUN_LOG_DAYS * DAY:
                shutil.rmtree(run)
                out.append(_rel(run, home))
    return out


def _rotate(log: Path) -> bool:
    if not log.is_file() or log.stat().st_size <= LOG_MAX_BYTES:
        return False
    oldest = log.with_name(f"{log.name}.{LOG_KEEP}")
    oldest.unlink(missing_ok=True)
    for i in range(LOG_KEEP - 1, 0, -1):
        older = log.with_name(f"{log.name}.{i}")
        if older.exists():
            older.rename(log.with_name(f"{log.name}.{i + 1}"))
    shutil.copyfile(log, log.with_name(f"{log.name}.1"))
    with log.open("r+b") as f:
        f.truncate(0)
    return True


def _logs(home: Path) -> list[str]:
    logs = [home / name for name in ROOT_LOGS] + sorted(home.glob("products/*/home/runner.log"))
    return [_rel(log, home) for log in logs if _rotate(log)]


def _telemetry(home: Path, now: float) -> list[str]:
    folder = home / "telemetry"
    if not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.iterdir()):
        if path.is_file() and ROTATED_TELEMETRY.match(path.name) and now - path.stat().st_mtime > TELEMETRY_DAYS * DAY:
            path.unlink()
            out.append(_rel(path, home))
    return out


def _utc(name: str) -> float:
    """YYYYMMDD の日の始まり（UTC）。"""
    return float(calendar.timegm(time.strptime(name, "%Y%m%d")))


def _removed(home: Path, now: float) -> list[str]:
    folder = home / "removed"
    if not folder.is_dir():
        return []
    out = []
    for day in sorted(p for p in folder.iterdir() if p.is_dir() and DATED.match(p.name)):
        if now - _utc(day.name) > REMOVED_DAYS * DAY:
            shutil.rmtree(day)
            out.append(_rel(day, home))
    return out


def _trial_records(checkout: Path) -> list[str]:
    runs = checkout / "runs"
    if not runs.is_dir():
        return []
    families: dict[str, list[Path]] = {}
    for path in runs.iterdir():
        found = TRIAL_RECORD.match(path.name)
        if path.is_dir() and found:
            families.setdefault(found.group(1), []).append(path)
    out = []
    for members in families.values():
        for old in sorted(members, key=_newest, reverse=True)[TRIAL_KEEP:]:
            shutil.rmtree(old)
            out.append(_rel(old, checkout))
    return sorted(out)


def tidy(home: Path, checkout: Path, *, now: float | None = None) -> dict[str, list[str]]:
    """残す期間を過ぎたものを片付け、消したもの・回したものを返す。"""
    now = time.time() if now is None else now
    report: dict[str, list[str]] = {"run_logs": [], "rotated": [], "telemetry": [], "removed": [], "trial_records": []}
    if home.is_dir():
        report["run_logs"] = _run_logs(home, now)
        report["rotated"] = _logs(home)
        report["telemetry"] = _telemetry(home, now)
        report["removed"] = _removed(home, now)
    report["trial_records"] = _trial_records(checkout)
    return report


def retire_trial_apps(home: Path, *, keep: int = TRIAL_KEEP, now: float | None = None) -> list[str]:
    """試しのアプリの最新 keep 個を残し、古いものを removed/<今日>/ へ移す。fleet を止めている間に呼ぶ。"""
    now = time.time() if now is None else now
    folder = home / "products"
    if not folder.is_dir():
        return []
    trials = sorted(p.name for p in folder.iterdir() if p.is_dir() and TRIAL_APP.match(p.name))
    old = trials[: max(len(trials) - keep, 0)]
    if old:
        target = home / "removed" / time.strftime("%Y%m%d", time.gmtime(now))
        target.mkdir(parents=True, exist_ok=True)
        for name in old:
            shutil.move(str(folder / name), str(target / name))
    return old
