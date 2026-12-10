"""観測の記録を DuckDB で読む（docs/slo.md・docs/observability.md の「集め方と置き場」、#114）。

Collector は `<root>/telemetry/{traces,metrics,logs}.jsonl` に OTLP の JSON Lines で書き、大きくなると
`logs-<時刻>.jsonl` のように回す。ここは回したものも含めて全部読む。書きかけの最後の行は飛ばす。

SLO の出来事（core.telemetry の FLEET_HEARTBEAT など）は、event_name の付いた OTLP のログ。
計算は core.slo、知らせのファイルは check() が書く。
"""

import json
import subprocess
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import duckdb

from application_creator.core import slo
from application_creator.core import telemetry as t

Value = str | int | float | bool

_EVENTS_SQL = """
WITH lines AS (SELECT json AS j FROM read_ndjson_objects($files, ignore_errors = true)),
resource_logs AS (SELECT unnest(CAST(j -> 'resourceLogs' AS JSON[])) AS r FROM lines),
scope_logs AS (
    SELECT r -> 'resource' AS res, unnest(CAST(r -> 'scopeLogs' AS JSON[])) AS s FROM resource_logs
),
records AS (SELECT res, unnest(CAST(s -> 'logRecords' AS JSON[])) AS l FROM scope_logs)
SELECT
    CAST(l ->> 'timeUnixNano' AS UBIGINT) AS nanos,
    l ->> 'eventName' AS name,
    CAST(l -> 'attributes' AS VARCHAR) AS attrs,
    CAST(res -> 'attributes' AS VARCHAR) AS resource
FROM records
WHERE coalesce(l ->> 'eventName', '') <> ''
ORDER BY nanos
"""


@dataclass(frozen=True)
class Event:
    at: float
    name: str
    attributes: dict[str, Value] = field(default_factory=dict)
    resource: dict[str, Value] = field(default_factory=dict)


def _value(v: dict[str, Any]) -> Value:
    """OTLP の JSON の AnyValue。intValue は文字列で来る。"""
    if "stringValue" in v:
        return str(v["stringValue"])
    if "boolValue" in v:
        return bool(v["boolValue"])
    if "intValue" in v:
        return int(v["intValue"])
    if "doubleValue" in v:
        return float(v["doubleValue"])
    return json.dumps(v, ensure_ascii=False)


def _attributes(raw: str | None) -> dict[str, Value]:
    if not raw:
        return {}
    return {a["key"]: _value(a.get("value") or {}) for a in json.loads(raw)}


def files(folder: Path, signal: str) -> list[str]:
    return sorted(str(p) for p in folder.glob(f"{signal}*.jsonl") if p.stat().st_size > 0)


def events(folder: Path) -> list[Event]:
    """event_name の付いたログ（SLO の出来事）を、時刻の順に。"""
    paths = files(folder, "logs") if folder.is_dir() else []
    if not paths:
        return []
    with duckdb.connect() as db:
        rows = db.execute(_EVENTS_SQL, {"files": paths}).fetchall()
    return [Event(nanos / 1e9, name, _attributes(attrs), _attributes(res)) for nanos, name, attrs, res in rows]


def _number(event: Event, key: str) -> float | None:
    value = event.attributes.get(key)
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def report(folder: Path, *, now: float, merges: Sequence[float]) -> list[slo.Status]:
    """SLO の 5 指標。merges は Application Creator の main のマージの時刻（git から。main_merges()）。"""
    found = events(folder)

    def named(name: str) -> list[Event]:
        return [e for e in found if e.name == name]

    def timed(name: str, key: str) -> list[tuple[float, float]]:
        return [(e.at, v) for e in named(name) if (v := _number(e, key)) is not None]

    made = {
        "fleet_up": slo.fleet_minutes(
            [e.at for e in named(t.FLEET_HEARTBEAT)],
            [e.at for e in named(t.FLEET_STOPPED)],
            now=now,
            slept=[(since, e.at) for e in named(t.FLEET_SLEPT) if (since := _number(e, t.SLEPT_FROM)) is not None],
        ),
        "recovery": slo.within(timed(t.RUNNER_RECOVERED, t.RECOVERY_DURATION), limit_s=slo.RECOVERY_LIMIT_S),
        "intake": slo.within(timed(t.INTAKE_TRIAGED, t.INTAKE_DURATION), limit_s=slo.INTAKE_LIMIT_S),
        "merge_on_green": slo.merge_checks(
            (e.at, e.attributes.get(t.MERGE_CI_GREEN) is True) for e in named(t.TASK_MERGED)
        ),
        "fresh_deploy": slo.fresh_deploy(merges, timed(t.SERVICE_STARTED, t.SERVICE_COMMIT_TIME), now=now),
    }
    return [slo.evaluate(o, made[o.key], now=now) for o in slo.OBJECTIVES]


def main_merges(repo: Path, *, now: float, window_s: float = slo.WINDOW_S + slo.DEPLOY_LIMIT_S) -> list[float]:
    """Application Creator の main（origin/main）に入ったコミットの時刻。

    squash マージなので、コミット 1 つがマージ 1 つ。

    取ってくる（fetch）のは受け口の update の仕事。ここは手元にあるものだけを読む。git でなければ空。
    """
    try:
        out = subprocess.run(
            ["git", "log", "--first-parent", "--format=%ct", f"--since={int(now - window_s)}", "origin/main"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return sorted(float(x) for x in out.stdout.split())


def _status_json(status: slo.Status) -> dict[str, Any]:
    return {
        "key": status.key,
        "title": status.title,
        "target": status.target,
        "good": status.good,
        "total": status.total,
        "ratio": status.ratio,
        "met": status.met,
        "budget_left": status.budget_left,
        "alerts": [asdict(a) | {"consumed": _finite(a.consumed)} for a in status.alerts],
    }


def _finite(x: float) -> float | None:
    """JSON に inf は書けないので None（予算が 0 の指標で 1 件でも落ちた）。"""
    return None if x == float("inf") else x


def _firing(alerts_file: Path) -> dict[str, bool]:
    state: dict[str, bool] = {}
    if alerts_file.exists():
        for line in alerts_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                state[row["key"]] = row["state"] == "firing"
    return state


def check(folder: Path, runs: Path, *, now: float | None = None, merges: Sequence[float] = ()) -> list[dict[str, Any]]:
    """SLO を計算して runs/slo.json に書き、知らせが鳴り始めたか止んだら runs/alerts.jsonl に足す。足した行を返す。"""
    now = time.time() if now is None else now
    statuses = report(folder, now=now, merges=merges)
    runs.mkdir(parents=True, exist_ok=True)
    (runs / "slo.json").write_text(
        json.dumps({"at": now, "objectives": [_status_json(s) for s in statuses]}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    alerts_file = runs / "alerts.jsonl"
    before = _firing(alerts_file)
    added = []
    for status in statuses:
        firing = bool(status.alerts)
        if firing == before.get(status.key, False):
            continue
        added.append(
            {
                "at": now,
                "key": status.key,
                "title": status.title,
                "state": "firing" if firing else "resolved",
                "windows": [
                    {"window_s": int(a.window_s), "consumed": _finite(a.consumed), "threshold": a.threshold}
                    for a in status.alerts
                ],
                "budget_left": status.budget_left,
            }
        )
    if added:
        with alerts_file.open("a", encoding="utf-8") as out:
            for row in added:
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
    return added
