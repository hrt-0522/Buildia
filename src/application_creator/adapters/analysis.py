"""観測の記録を DuckDB で読む（docs/slo.md・docs/observability.md の「集め方と置き場」、#114）。

Collector は `<root>/telemetry/{traces,metrics,logs}.jsonl` に OTLP の JSON Lines で書き、大きくなると
`logs-<時刻>.jsonl` のように回す。ここは回したものも含めて全部読む。書きかけの最後の行は飛ばす。

SLO の出来事（core.telemetry の FLEET_HEARTBEAT など）は、event_name の付いた OTLP のログ。
計算は core.slo、知らせのファイルは check() が書く。
"""

import json
import os
import subprocess
import tempfile
import threading
import time
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import duckdb

from application_creator.core import slo
from application_creator.core import telemetry as t
from application_creator.core.evaluation import JUDGE_PREFIX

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


# メトリクス（品質と費用・評価の画面。#114）

_POINTS_SQL = """
WITH lines AS (SELECT json AS j FROM read_ndjson_objects($files, ignore_errors = true)),
resource_metrics AS (SELECT unnest(CAST(j -> 'resourceMetrics' AS JSON[])) AS r FROM lines),
scope_metrics AS (
    SELECT r -> 'resource' AS res, unnest(CAST(r -> 'scopeMetrics' AS JSON[])) AS s FROM resource_metrics
),
metrics AS (SELECT res, unnest(CAST(s -> 'metrics' AS JSON[])) AS m FROM scope_metrics),
points AS (
    SELECT
        res,
        m ->> 'name' AS name,
        unnest(
            CAST(
                coalesce(m -> 'sum' -> 'dataPoints', m -> 'gauge' -> 'dataPoints', m -> 'histogram' -> 'dataPoints')
                AS JSON[]
            )
        ) AS p
    FROM metrics
)
SELECT
    name,
    CAST(p -> 'attributes' AS VARCHAR),
    CAST(res -> 'attributes' AS VARCHAR),
    CAST(coalesce(p ->> 'startTimeUnixNano', '0') AS UBIGINT),
    CAST(coalesce(p ->> 'timeUnixNano', '0') AS UBIGINT),
    coalesce(TRY_CAST(p ->> 'asInt' AS DOUBLE), TRY_CAST(p ->> 'asDouble' AS DOUBLE)),
    TRY_CAST(p ->> 'count' AS BIGINT),
    TRY_CAST(p ->> 'sum' AS DOUBLE),
    TRY_CAST(p ->> 'max' AS DOUBLE)
FROM points
"""


@dataclass(frozen=True)
class Point:
    """メトリクスの点 1 つ。sum と gauge は value、histogram は count と total と peak（その系列の最大）。"""

    name: str
    attributes: dict[str, Value]
    resource: dict[str, Value]
    start: float
    at: float
    value: float | None = None
    count: int | None = None
    total: float | None = None
    peak: float | None = None


def _read_points(paths: list[str]) -> list[Point]:
    with duckdb.connect() as db:
        rows = db.execute(_POINTS_SQL, {"files": paths}).fetchall()
    return [
        Point(name, _attributes(attrs), _attributes(res), start / 1e9, at / 1e9, value, count, total, peak)
        for name, attrs, res, start, at, value, count, total, peak in rows
    ]


def points(folder: Path) -> list[Point]:
    paths = files(folder, "metrics") if folder.is_dir() else []
    return _read_points(paths) if paths else []


SeriesKey = tuple[str, str, str, float]


def _series_key(p: Point) -> SeriesKey:
    return (p.name, json.dumps(p.attributes, sort_keys=True), json.dumps(p.resource, sort_keys=True), p.start)


def _keep_last(last: dict[SeriesKey, Point], found: Iterable[Point]) -> None:
    for p in found:
        key = _series_key(p)
        if key not in last or p.at >= last[key].at:
            last[key] = p


def _latest(found: Sequence[Point]) -> list[Point]:
    """累積のメトリクスは送るたびに同じ数を含む。系列（名前・属性・リソース・始まり）ごとに最後の点だけを使う。

    プロセスを起こし直すと始まりが変わるので、別の系列として足される。
    """
    last: dict[SeriesKey, Point] = {}
    _keep_last(last, found)
    return list(last.values())


_MARK = 64  # 読み終えたところの手前の何バイトを覚えるか（ファイルが書き換えられたかを見る）


@dataclass
class _Read:
    """1 つのファイルの、読み終えたところと、そこまでの系列ごとの最後の点。"""

    inode: int
    offset: int = 0
    mark: bytes = b""
    last: dict[SeriesKey, Point] = field(default_factory=dict)


class LatestPoints:
    """系列ごとの最後の点（_latest(points(folder)) と同じ答え）を、ファイルの増えた分だけ読んで保つ（#186、ADR 0106）。

    Collector はファイルの後ろに足していくだけなので、読み終えたところ（行の終わり）を覚え、次はそこから読む。
    次のときは頭から読み直す：ファイルが消えた・別のファイルになった（inode）・短くなった・読み終えたところの手前が
    変わった（書き換え）。改行で終わらない最後の行は、JSON として読めれば数に入れ、読み終えたところには含めない
    （書きかけなら読めないので飛ばす。全部読むときの ignore_errors と同じ）。
    """

    def __init__(self) -> None:
        self._files: dict[str, _Read] = {}
        self._lock = threading.Lock()
        self.lines_read = 0  # 読んだ行の数（テストで、増えた分だけ読んだかを見る）

    def __call__(self, folder: Path) -> list[Point]:
        paths = files(folder, "metrics") if folder.is_dir() else []
        with self._lock:
            for gone in [k for k in self._files if Path(k).parent == folder and k not in paths]:
                del self._files[gone]  # 消えたファイル
            last: dict[SeriesKey, Point] = {}
            for path in paths:
                _keep_last(last, self._update(path).last.values())
                tail = self._tail(path)
                if tail:
                    _keep_last(last, tail)
            return list(last.values())

    def _update(self, path: str) -> _Read:
        st = os.stat(path)
        read = self._files.get(path)
        if read is not None and (read.inode != st.st_ino or st.st_size < read.offset or self._changed(path, read)):
            read = None
        if read is None:
            read = self._files[path] = _Read(st.st_ino)
        if st.st_size > read.offset:
            with open(path, "rb") as f:
                f.seek(read.offset)
                chunk = f.read(st.st_size - read.offset)
            end = chunk.rfind(b"\n") + 1
            if end:
                _keep_last(read.last, self._parse(chunk[:end]))
                read.offset += end
                read.mark = (read.mark + chunk[:end])[-_MARK:]
        return read

    @staticmethod
    def _changed(path: str, read: _Read) -> bool:
        if not read.mark:
            return False
        with open(path, "rb") as f:
            f.seek(read.offset - len(read.mark))
            return f.read(len(read.mark)) != read.mark

    def _tail(self, path: str) -> list[Point]:
        """読み終えたところより後ろの、改行で終わらない最後の行。JSON として読めるときだけ。"""
        read = self._files[path]
        with open(path, "rb") as f:
            f.seek(read.offset)
            rest = f.read()
        if not rest.strip():
            return []
        try:
            json.loads(rest)
        except ValueError:
            return []
        return self._parse(rest + b"\n", count=False)

    def _parse(self, data: bytes, *, count: bool = True) -> list[Point]:
        if count:
            self.lines_read += data.count(b"\n")
        with tempfile.NamedTemporaryFile(suffix=".jsonl") as tmp:
            tmp.write(data)
            tmp.flush()
            return _read_points([tmp.name])


LATEST = LatestPoints()  # サーバーの中で 1 つ（品質と費用・評価の画面が使う）


def _of(p: Point, product: str | None) -> bool:
    """そのプロダクトの点か。product が None（1 つだけ動かす形）なら、すべて。"""
    return product is None or p.attributes.get(t.PRODUCT) == product


def quality(folder: Path, *, product: str | None, task_ids: set[str]) -> dict[str, Any]:
    """品質と費用（良くなっているか）。役のコンテナの Claude Code のメトリクスは、そのプロダクトのタスクのものだけ。"""
    found = LATEST(folder)
    mine = [p for p in found if _of(p, product)]
    agent = [p for p in found if p.resource.get(t.TASK_ID) in task_ids]

    gates: dict[tuple[str, str], int] = {}
    for p in mine:
        if p.name == t.GATE_VERDICTS:
            key = (str(p.attributes.get(t.EVALUATION_NAME, "")), str(p.attributes.get(t.EVALUATION_LABEL, "")))
            gates[key] = gates.get(key, 0) + int(p.value or 0)
    attempts = [p for p in mine if p.name == t.ATTEMPTS_TO_MERGE]
    merged = sum(p.count or 0 for p in attempts)
    waits: dict[str, tuple[int, float]] = {}
    for p in mine:
        if p.name == t.WAIT_DURATION:
            kind = str(p.attributes.get(t.WAIT_KIND, ""))
            count, seconds = waits.get(kind, (0, 0.0))
            waits[kind] = (count + (p.count or 0), seconds + (p.total or 0.0))
    tokens: dict[tuple[str, str], float] = {}
    for p in agent:
        if p.name == "claude_code.token.usage":
            key = (str(p.attributes.get("type", "")), str(p.attributes.get("model", "")))
            tokens[key] = tokens.get(key, 0.0) + (p.value or 0.0)
    return {
        "gates": [{"gate": g, "label": label, "count": n} for (g, label), n in sorted(gates.items())],
        "attempts": {
            "merged": merged,
            "mean": sum(p.total or 0.0 for p in attempts) / merged if merged else None,
        },
        "waits": [{"kind": k, "count": c, "seconds": s} for k, (c, s) in sorted(waits.items())],
        "tokens": [{"type": ty, "model": m, "count": int(n)} for (ty, m), n in sorted(tokens.items())],
        "cost_usd": sum(p.value or 0.0 for p in agent if p.name == "claude_code.cost.usage"),
        **_quality_more(mine),
    }


MB = 1024 * 1024  # メモリとディスクはバイト（By）で送られる


def _histograms(found: Sequence[Point], name: str, key: str) -> dict[str, tuple[int, float, float | None]]:
    """histogram の系列を属性 key の値ごとに足す：(数, 合計, 最大)。"""
    out: dict[str, tuple[int, float, float | None]] = {}
    for p in found:
        if p.name != name:
            continue
        k = str(p.attributes.get(key, ""))
        count, total, peak = out.get(k, (0, 0.0, None))
        if p.peak is not None:
            peak = p.peak if peak is None else max(peak, p.peak)
        out[k] = (count + (p.count or 0), total + (p.total or 0.0), peak)
    return out


def _quality_more(mine: Sequence[Point]) -> dict[str, Any]:
    """#143：CI を待った時間・人の確認待ち・入口の Issue からマージまで・コンテナのメモリ・ディスクの空き。"""
    ci = _histograms(mine, t.CI_DURATION, t.CI_RESULT)
    lead = _histograms(mine, t.ISSUE_LEAD_TIME, t.ISSUE_KIND)
    memory = _histograms(mine, t.CONTAINER_MEMORY_MAX, t.AGENT_NAME)
    stops: dict[str, int] = {}
    for p in mine:
        if p.name == t.STOPPED_FOR_HUMAN:
            kind = str(p.attributes.get(t.FINGERPRINT_KIND, ""))
            stops[kind] = stops.get(kind, 0) + int(p.value or 0)
    disk: dict[str, Point] = {}  # gauge は、場所ごとに一番新しい値だけ
    for p in mine:
        if p.name == t.DISK_FREE and p.value is not None:
            where = str(p.attributes.get(t.DISK_LOCATION, ""))
            if where not in disk or p.at >= disk[where].at:
                disk[where] = p
    return {
        "ci": [{"result": r, "count": c, "seconds": s} for r, (c, s, _) in sorted(ci.items())],
        "human_stops": [{"kind": k, "count": n} for k, n in sorted(stops.items())],
        "lead_times": [
            {"kind": k, "count": c, "mean_s": s / c if c else None} for k, (c, s, _) in sorted(lead.items())
        ],
        "memory": [
            {"role": r, "count": c, "max_mb": peak / MB if peak is not None else None}
            for r, (c, _, peak) in sorted(memory.items())
        ],
        "disk": [
            {"location": where, "free_mb": (p.value or 0.0) / MB, "at": p.at} for where, p in sorted(disk.items())
        ],
    }


_EVALUATIONS_SQL = """
WITH lines AS (SELECT json AS j FROM read_ndjson_objects($files, ignore_errors = true)),
resource_spans AS (SELECT unnest(CAST(j -> 'resourceSpans' AS JSON[])) AS r FROM lines),
scope_spans AS (SELECT unnest(CAST(r -> 'scopeSpans' AS JSON[])) AS s FROM resource_spans),
spans AS (SELECT unnest(CAST(s -> 'spans' AS JSON[])) AS sp FROM scope_spans),
events AS (SELECT sp ->> 'spanId' AS span_id, unnest(CAST(sp -> 'events' AS JSON[])) AS e FROM spans)
SELECT span_id, CAST(e -> 'attributes' AS VARCHAR)
FROM events
WHERE e ->> 'name' = $event
"""


_EXTERNAL: dict[str, tuple[tuple[tuple[str, int, int], ...], list[tuple[str, dict[str, Value]]]]] = {}
_EXTERNAL_LOCK = threading.Lock()


def external_results(folder: Path) -> list[tuple[str, dict[str, Value]]]:
    """スパンの中の評価の記録（約束 3）のうち、外からの採点（evaluator.kind=external）。(スパンの ID, 属性)。

    ファイル（名前・大きさ・変えた時刻）が前と同じなら、前に読んだ答えを返す（#186）。
    """
    paths = files(folder, "traces") if folder.is_dir() else []
    if not paths:
        return []
    stamp = tuple((p, (st := os.stat(p)).st_size, st.st_mtime_ns) for p in paths)
    with _EXTERNAL_LOCK:
        cached = _EXTERNAL.get(str(folder))
        if cached is not None and cached[0] == stamp:
            return list(cached[1])
        found = _read_external(paths)
        _EXTERNAL[str(folder)] = (stamp, found)
        return list(found)


def _read_external(paths: list[str]) -> list[tuple[str, dict[str, Value]]]:
    with duckdb.connect() as db:
        rows = db.execute(_EVALUATIONS_SQL, {"files": paths, "event": t.EVALUATION_EVENT}).fetchall()
    found = [(str(span), _attributes(attrs)) for span, attrs in rows]
    return [(span, a) for span, a in found if a.get(t.EVALUATOR_KIND) == "external"]


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


# 外からの採点の名前（core.evaluation.SCORE_NAMES）→ 画面の列。平均を出す
_EXTERNAL_COLUMNS = {
    "hidden_tests": "hidden_tests",
    "merged": "merged_rate",
    "attempts": "attempts_mean",
    "stopped_for_human": "stopped_for_human_rate",
    "gate_leak": "gate_leak_rate",
    "cost_usd": "cost_usd_mean",
    "duration_s": "duration_s_mean",
}


def _external(found: list[tuple[str, dict[str, Value]]]) -> dict[str, dict[str, Any]]:
    """設定のバージョンごとの、外からの採点の平均（評価の実験。docs/evaluation.md、#117）。

    実験は Application Creator の設定を比べるもので、プロダクトを問わない。そこでプロダクトでは絞らない。
    judge.* は LLM の採点役の点（参考。後の PR で入る）で、観点ごとに平均する。
    """
    scores: dict[str, dict[str, list[float]]] = {}
    for _, attrs in found:
        version = str(attrs.get(t.CONFIG_VERSION, ""))
        name = str(attrs.get(t.EVALUATION_NAME, ""))
        value = attrs.get(t.EVALUATION_SCORE)
        if not version or not isinstance(value, int | float) or isinstance(value, bool):
            continue
        scores.setdefault(version, {}).setdefault(name, []).append(float(value))
    out = {}
    for version, by_name in scores.items():
        row: dict[str, Any] = {"runs": len(by_name.get("hidden_tests", []))}
        row |= {column: _mean(by_name.get(name, [])) for name, column in _EXTERNAL_COLUMNS.items()}
        row["judge"] = {
            name.removeprefix(JUDGE_PREFIX): _mean(values)
            for name, values in sorted(by_name.items())
            if name.startswith(JUDGE_PREFIX)
        }
        out[version] = row
    return out


def evaluation(folder: Path, *, product: str | None) -> list[dict[str, Any]]:
    """評価の枠（どの設定が良いか）：設定のバージョンごとの、関門の判定とマージまでの試行の数（そのプロダクトの
    もの）と、外からの採点（評価の実験のもの。無ければ None）。
    """
    found = [p for p in LATEST(folder) if _of(p, product)]
    external = _external(external_results(folder))
    configs: dict[str, dict[str, Any]] = {}

    def row(version: str) -> dict[str, Any]:
        return configs.setdefault(
            version,
            {"config_version": version, "gates": {"pass": 0, "fail": 0, "human": 0}, "merged": 0, "attempts": 0.0},
        )

    for p in found:
        version = str(p.attributes.get(t.CONFIG_VERSION, ""))
        if not version:
            continue
        if p.name == t.GATE_VERDICTS:
            label = str(p.attributes.get(t.EVALUATION_LABEL, ""))
            if label in t.GATE_LABELS:
                row(version)["gates"][label] += int(p.value or 0)
        elif p.name == t.ATTEMPTS_TO_MERGE:
            row(version)["merged"] += p.count or 0
            row(version)["attempts"] += p.total or 0.0
    for version in external:
        row(version)
    out = []
    for version in sorted(configs):
        c = configs[version]
        judged = sum(c["gates"].values())
        out.append(
            {
                "config_version": version,
                "gates": c["gates"],
                "pass_rate": c["gates"]["pass"] / judged if judged else None,
                "merged": c["merged"],
                "attempts_mean": c["attempts"] / c["merged"] if c["merged"] else None,
                "external": None,  # v1 の互換のために残す（いつも null）
                "experiment": external.get(version),
            }
        )
    return out
