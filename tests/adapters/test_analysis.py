"""Collector のファイル（OTLP の JSON Lines）を DuckDB で読み、SLO を計算する（docs/slo.md、#114）。

ファイルは Collector の file 出力と同じ形の作り物。本物の Collector で書いたものは tests/integration/test_collector.py。
"""

import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from application_creator.adapters import analysis
from application_creator.core import slo
from application_creator.core import telemetry as t

NOW = 1_800_000_000.0
Record = tuple[float, str, dict[str, object]]


def _value(v: object) -> dict[str, object]:
    if isinstance(v, bool):
        return {"boolValue": v}
    if isinstance(v, int):
        return {"intValue": str(v)}
    if isinstance(v, float):
        return {"doubleValue": v}
    return {"stringValue": str(v)}


def log_line(*records: Record, version: str = "abc") -> str:
    return json.dumps(
        {
            "resourceLogs": [
                {
                    "resource": {"attributes": [{"key": t.SERVICE_VERSION, "value": _value(version)}]},
                    "scopeLogs": [
                        {
                            "scope": {"name": "application_creator"},
                            "logRecords": [
                                {
                                    "timeUnixNano": str(int(at * 1e9)),
                                    "eventName": name,
                                    "body": {"stringValue": name},
                                    "attributes": [{"key": k, "value": _value(v)} for k, v in attrs.items()],
                                }
                                for at, name, attrs in records
                            ],
                        }
                    ],
                }
            ]
        }
    )


def write(folder: Path, name: str, lines: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_events_are_read_from_all_rotated_files(tmp_path: Path) -> None:
    write(tmp_path, "logs-2026-12-01T00-00-00.000.jsonl", [log_line((NOW - 100, t.FLEET_HEARTBEAT, {}))])
    write(
        tmp_path,
        "logs.jsonl",
        [
            log_line((NOW - 50, t.INTAKE_TRIAGED, {t.INTAKE_DURATION: 30.5, t.ISSUE_NUMBER: 7})),
            '{"resourceLogs": [',  # 書きかけの行は飛ばす
        ],
    )
    write(tmp_path, "traces.jsonl", ['{"resourceSpans": []}'])
    events = analysis.events(tmp_path)
    assert [(e.name, round(e.at)) for e in events] == [
        (t.FLEET_HEARTBEAT, round(NOW - 100)),
        (t.INTAKE_TRIAGED, round(NOW - 50)),
    ]
    assert events[1].attributes == {t.INTAKE_DURATION: 30.5, t.ISSUE_NUMBER: 7}
    assert events[0].resource[t.SERVICE_VERSION] == "abc"


def test_plain_logs_are_not_events(tmp_path: Path) -> None:
    line = json.loads(log_line((NOW, "x", {})))
    del line["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]["eventName"]
    write(tmp_path, "logs.jsonl", [json.dumps(line)])
    assert analysis.events(tmp_path) == []


def test_no_files_no_events(tmp_path: Path) -> None:
    assert analysis.events(tmp_path / "missing") == []


def test_the_report_has_the_five_objectives(tmp_path: Path) -> None:
    beats: list[Record] = [(NOW - 3600 + 30 * i, t.FLEET_HEARTBEAT, {}) for i in range(120)]
    write(
        tmp_path,
        "logs.jsonl",
        [
            log_line(*beats),
            log_line((NOW - 1000, t.RUNNER_RECOVERED, {t.RECOVERY_DURATION: 40.0})),
            log_line((NOW - 900, t.TASK_MERGED, {t.MERGE_CI_GREEN: True})),
            log_line((NOW - 7200, t.SERVICE_STARTED, {t.SERVICE_COMMIT_TIME: NOW - 7300})),
        ],
    )
    report = analysis.report(tmp_path, now=NOW, merges=[NOW - 7300])
    by_key = {s.key: s for s in report}
    assert list(by_key) == [o.key for o in slo.OBJECTIVES]
    assert by_key["fleet_up"].total == 60
    assert by_key["fleet_up"].met
    assert by_key["recovery"].good == 1
    assert by_key["intake"].total == 0
    assert by_key["merge_on_green"].met
    assert by_key["fresh_deploy"].good == 1


def test_a_fake_outage_rings_the_alert(tmp_path: Path) -> None:
    """作り物で知らせを鳴らす：fleet の印が 30 分途切れると、1 時間と 6 時間の窓の知らせが出る。"""
    beats: list[Record] = [(NOW - 86400 + 30 * i, t.FLEET_HEARTBEAT, {}) for i in range(2880 - 60)]
    write(tmp_path, "logs.jsonl", [log_line(*beats)])
    runs = tmp_path / "runs"
    fired = analysis.check(tmp_path, runs, now=NOW, merges=[])
    assert [(a["key"], a["state"]) for a in fired] == [("fleet_up", "firing")]
    lines = [json.loads(x) for x in (runs / "alerts.jsonl").read_text(encoding="utf-8").splitlines()]
    assert lines[0]["key"] == "fleet_up"
    assert {w["window_s"] for w in lines[0]["windows"]} == {3600, 21600}
    assert json.loads((runs / "slo.json").read_text(encoding="utf-8"))["objectives"][0]["key"] == "fleet_up"
    # 鳴り続けている間は、もう一度書かない
    assert analysis.check(tmp_path, runs, now=NOW + 1, merges=[]) == []
    # 戻ったら「戻った」を書く
    more: list[Record] = [(NOW + 30 * i, t.FLEET_HEARTBEAT, {}) for i in range(1, 2 * 60 * 7)]
    write(tmp_path, "logs-2.jsonl", [log_line(*more)])
    resolved = analysis.check(tmp_path, runs, now=NOW + 7 * 3600, merges=[])
    assert [(a["key"], a["state"]) for a in resolved] == [("fleet_up", "resolved")]


# メトリクス（品質と費用・評価の画面。#114）


def metric_line(
    name: str,
    points: list[dict[str, object]],
    *,
    kind: str = "sum",
    resource: Mapping[str, object] | None = None,
) -> str:
    def point(p: dict[str, object]) -> dict[str, object]:
        out: dict[str, object] = {
            "startTimeUnixNano": str(int(float(str(p.get("start", 0))) * 1e9)),
            "timeUnixNano": str(int(float(str(p["at"])) * 1e9)),
            "attributes": [{"key": k, "value": _value(v)} for k, v in dict(p.get("attrs", {})).items()],  # type: ignore[call-overload]
        }
        if kind == "histogram":
            out |= {"count": str(p["count"]), "sum": p["sum"]}
            if "max" in p:
                out["max"] = p["max"]
        else:
            out |= {"asInt": str(p["value"])} if isinstance(p["value"], int) else {"asDouble": p["value"]}
        return out

    body = {"dataPoints": [point(p) for p in points]}
    return json.dumps(
        {
            "resourceMetrics": [
                {
                    "resource": {"attributes": [{"key": k, "value": _value(v)} for k, v in (resource or {}).items()]},
                    "scopeMetrics": [{"scope": {"name": "x"}, "metrics": [{"name": name, kind: body}]}],
                }
            ]
        }
    )


def gate(name: str, label: str, value: int, at: float, product: str = "todo", config: str = "c1") -> dict[str, object]:
    attrs = {
        t.EVALUATION_NAME: name,
        t.EVALUATION_LABEL: label,
        t.EVALUATOR_KIND: "gate",
        t.PRODUCT: product,
        t.CONFIG_VERSION: config,
    }
    return {"at": at, "value": value, "attrs": attrs}


def test_cumulative_points_are_counted_once_per_series(tmp_path: Path) -> None:
    """累積のメトリクスは、送るたびに同じ数を含む。系列ごとに最後の値を使う。起こし直し（start が変わる）は足す。"""
    write(
        tmp_path,
        "metrics.jsonl",
        [
            metric_line(t.GATE_VERDICTS, [gate("ci", "pass", 1, 10)]),
            metric_line(t.GATE_VERDICTS, [gate("ci", "pass", 3, 20)]),
            metric_line(t.GATE_VERDICTS, [gate("ci", "pass", 2, 40) | {"start": 30}]),  # 起こし直したあと
            metric_line(t.GATE_VERDICTS, [gate("ci", "fail", 1, 20)]),
            metric_line(t.GATE_VERDICTS, [gate("ci", "pass", 7, 20, product="other")]),
        ],
    )
    q = analysis.quality(tmp_path, product="todo", task_ids=set())
    assert q["gates"] == [
        {"gate": "ci", "label": "fail", "count": 1},
        {"gate": "ci", "label": "pass", "count": 5},
    ]


def test_quality_has_attempts_waits_tokens_and_cost(tmp_path: Path) -> None:
    stamp = {t.PRODUCT: "todo", t.CONFIG_VERSION: "c1"}
    agent = {t.TASK_ID: "T1"}
    write(
        tmp_path,
        "metrics.jsonl",
        [
            metric_line(t.ATTEMPTS_TO_MERGE, [{"at": 5, "count": 2, "sum": 3.0, "attrs": stamp}], kind="histogram"),
            metric_line(
                t.WAIT_DURATION,
                [{"at": 5, "count": 1, "sum": 60.0, "attrs": stamp | {t.WAIT_KIND: "rate_limit"}}],
                kind="histogram",
            ),
            metric_line(
                "claude_code.token.usage",
                [{"at": 5, "value": 1000, "attrs": {"type": "input", "model": "m"}}],
                resource=agent,
            ),
            metric_line("claude_code.cost.usage", [{"at": 5, "value": 0.25, "attrs": {"model": "m"}}], resource=agent),
            metric_line(
                "claude_code.cost.usage", [{"at": 5, "value": 9.0, "attrs": {"model": "m"}}], resource={t.TASK_ID: "X"}
            ),
        ],
    )
    q = analysis.quality(tmp_path, product="todo", task_ids={"T1"})
    assert q["attempts"] == {"merged": 2, "mean": 1.5}
    assert q["waits"] == [{"kind": "rate_limit", "count": 1, "seconds": 60.0}]
    assert q["tokens"] == [{"type": "input", "model": "m", "count": 1000}]
    assert q["cost_usd"] == 0.25


MB = 1024 * 1024


def test_quality_has_ci_human_stops_lead_times_memory_and_disk(tmp_path: Path) -> None:
    """#143 の残りのメトリクス。ほかのプロダクトのものは数えない。ディスクは場所ごとに一番新しい値。"""
    stamp = {t.PRODUCT: "todo", t.CONFIG_VERSION: "c1"}
    other = {t.PRODUCT: "other", t.CONFIG_VERSION: "c1"}
    write(
        tmp_path,
        "metrics.jsonl",
        [
            metric_line(
                t.CI_DURATION,
                [
                    {"at": 5, "count": 3, "sum": 300.0, "attrs": stamp | {t.CI_RESULT: "success"}},
                    {"at": 5, "count": 1, "sum": 60.0, "attrs": stamp | {t.CI_RESULT: "failure"}},
                    {"at": 5, "count": 9, "sum": 900.0, "attrs": other | {t.CI_RESULT: "success"}},
                ],
                kind="histogram",
            ),
            metric_line(t.STOPPED_FOR_HUMAN, [{"at": 5, "value": 2, "attrs": stamp | {t.FINGERPRINT_KIND: "test"}}]),
            metric_line(
                t.ISSUE_LEAD_TIME,
                [{"at": 5, "count": 2, "sum": 7200.0, "attrs": stamp | {t.ISSUE_KIND: "fix"}}],
                kind="histogram",
            ),
            metric_line(
                t.CONTAINER_MEMORY_MAX,
                [
                    {
                        "at": 5,
                        "count": 2,
                        "sum": 600.0 * MB,
                        "max": 400.0 * MB,
                        "attrs": stamp | {t.AGENT_NAME: "実装役"},
                    },
                    {
                        "at": 9,
                        "start": 8,
                        "count": 1,
                        "sum": 512.0 * MB,
                        "max": 512.0 * MB,
                        "attrs": stamp | {t.AGENT_NAME: "実装役"},
                    },
                ],
                kind="histogram",
            ),
            metric_line(
                t.DISK_FREE,
                [
                    {"at": 5, "value": 9000.0 * MB, "attrs": stamp | {t.DISK_LOCATION: "host"}},
                    {"at": 7, "value": 8000.0 * MB, "attrs": stamp | {t.DISK_LOCATION: "host"}},
                    {"at": 6, "value": 5000.0 * MB, "attrs": stamp | {t.DISK_LOCATION: "vm"}},
                ],
                kind="gauge",
            ),
        ],
    )
    q = analysis.quality(tmp_path, product="todo", task_ids=set())
    assert q["ci"] == [
        {"result": "failure", "count": 1, "seconds": 60.0},
        {"result": "success", "count": 3, "seconds": 300.0},
    ]
    assert q["human_stops"] == [{"kind": "test", "count": 2}]
    assert q["lead_times"] == [{"kind": "fix", "count": 2, "mean_s": 3600.0}]
    assert q["memory"] == [{"role": "実装役", "count": 3, "max_mb": 512.0}]
    assert q["disk"] == [
        {"location": "host", "free_mb": 8000.0, "at": 7.0},
        {"location": "vm", "free_mb": 5000.0, "at": 6.0},
    ]


def test_evaluation_compares_config_versions(tmp_path: Path) -> None:
    write(
        tmp_path,
        "metrics.jsonl",
        [
            metric_line(
                t.GATE_VERDICTS,
                [
                    gate("ci", "pass", 3, 10, config="c1"),
                    gate("ci", "fail", 1, 10, config="c1"),
                    gate("ci", "pass", 1, 10, config="c2"),
                ],
            ),
            metric_line(
                t.ATTEMPTS_TO_MERGE,
                [{"at": 10, "count": 2, "sum": 2.0, "attrs": {t.PRODUCT: "todo", t.CONFIG_VERSION: "c2"}}],
                kind="histogram",
            ),
        ],
    )
    configs = analysis.evaluation(tmp_path, product="todo")
    assert [c["config_version"] for c in configs] == ["c1", "c2"]
    assert configs[0]["gates"] == {"pass": 3, "fail": 1, "human": 0}
    assert configs[0]["pass_rate"] == 0.75
    assert configs[1]["attempts_mean"] == 1.0
    assert configs[0]["experiment"] is None  # 評価の実験の記録（トレース）が無ければ、外からの採点は無い


def external(name: str, score: float, config: str, product: str = "eval:starter@v1/p1") -> dict[str, object]:
    return {
        t.EVALUATION_NAME: name,
        t.EVALUATION_SCORE: score,
        t.EVALUATOR_KIND: "external",
        t.EVALUATOR_VERSION: "harness-1",
        t.PRODUCT: product,
        t.CONFIG_VERSION: config,
    }


def trace_line(spans: list[list[dict[str, object]]]) -> str:
    """Collector の file 出力（OTLP の JSON）の形のトレース。スパン 1 つに、評価の記録（出来事）を並べる。"""
    return json.dumps(
        {
            "resourceSpans": [
                {
                    "resource": {"attributes": [{"key": t.SERVICE_NAME, "value": _value("application-creator")}]},
                    "scopeSpans": [
                        {
                            "scope": {"name": "application_creator"},
                            "spans": [
                                {
                                    "traceId": f"{i:032x}",
                                    "spanId": f"{i:016x}",
                                    "name": "evaluation p",
                                    "startTimeUnixNano": "1",
                                    "endTimeUnixNano": "2",
                                    "events": [
                                        {
                                            "timeUnixNano": "2",
                                            "name": t.EVALUATION_EVENT,
                                            "attributes": [{"key": k, "value": _value(v)} for k, v in e.items()],
                                        }
                                        for e in events
                                    ],
                                }
                                for i, events in enumerate(spans, start=1)
                            ],
                        }
                    ],
                }
            ]
        }
    )


def run_scores(
    config: str, hidden: float, *, merged: int = 1, leak: int = 0, human: int = 0
) -> list[dict[str, object]]:
    return [
        external("hidden_tests", hidden, config),
        external("merged", merged, config),
        external("attempts", 1 + human, config),
        external("stopped_for_human", human, config),
        external("gate_leak", leak, config),
        external("cost_usd", 0.5, config),
        external("duration_s", 60.0, config),
    ]


def test_evaluation_adds_external_scores_per_config(tmp_path: Path) -> None:
    """外からの採点（評価の実験、#117）は設定のバージョンごとに平均する。実験の記録はプロダクトを問わず数える。"""
    write(tmp_path, "metrics.jsonl", [metric_line(t.GATE_VERDICTS, [gate("ci", "pass", 3, 10, config="c1")])])
    gate_event: dict[str, object] = {
        t.EVALUATION_NAME: "ci",
        t.EVALUATION_LABEL: "pass",
        t.EVALUATOR_KIND: "gate",
        t.CONFIG_VERSION: "c1",
    }
    write(
        tmp_path,
        "traces.jsonl",
        [
            trace_line(
                [run_scores("c1", 1.0), [*run_scores("c1", 0.6, leak=1), external("judge.readability", 4, "c1")]]
            ),
            trace_line([run_scores("c3", 0.0, merged=0, human=1), [gate_event]]),
            '{"resourceSpans": [',  # 書きかけの行は飛ばす
        ],
    )
    configs = {c["config_version"]: c for c in analysis.evaluation(tmp_path, product="todo")}
    assert sorted(configs) == ["c1", "c3"]
    assert configs["c1"]["gates"] == {"pass": 3, "fail": 0, "human": 0}
    assert configs["c1"]["external"] is None
    assert configs["c1"]["experiment"] == {
        "runs": 2,
        "hidden_tests": 0.8,
        "merged_rate": 1.0,
        "attempts_mean": 1.0,
        "stopped_for_human_rate": 0.0,
        "gate_leak_rate": 0.5,
        "cost_usd_mean": 0.5,
        "duration_s_mean": 60.0,
        "judge": {"readability": 4.0},
    }
    c3 = configs["c3"]
    assert (c3["pass_rate"], c3["merged"], c3["attempts_mean"]) == (None, 0, None)
    assert c3["experiment"]["stopped_for_human_rate"] == 1.0
    assert c3["experiment"]["judge"] == {}


def test_no_metrics_files(tmp_path: Path) -> None:
    q = analysis.quality(tmp_path / "missing", product="todo", task_ids=set())
    assert q == {
        "gates": [],
        "attempts": {"merged": 0, "mean": None},
        "waits": [],
        "tokens": [],
        "cost_usd": 0.0,
        "ci": [],
        "human_stops": [],
        "lead_times": [],
        "memory": [],
        "disk": [],
    }
    assert analysis.evaluation(tmp_path / "missing", product="todo") == []


# 増えた分だけ読む（#186、ADR 0106）。画面は数秒ごとに品質と費用・評価を読み直す


def _series(i: int, at: float) -> str:
    return metric_line(t.GATE_VERDICTS, [gate("ci", "pass", i, at, config=f"c{i % 3}")])


def _same(cache: analysis.LatestPoints, folder: Path) -> None:
    """増えた分だけ読んだ答えが、全部読み直した答えと同じ。"""

    def key(p: analysis.Point) -> str:
        return json.dumps([p.name, p.attributes, p.resource, p.start, p.at, p.value], sort_keys=True)

    assert sorted(map(key, cache(folder))) == sorted(map(key, analysis._latest(analysis.points(folder))))


def test_only_the_appended_lines_are_read_again(tmp_path: Path) -> None:
    cache = analysis.LatestPoints()
    write(tmp_path, "metrics.jsonl", [_series(i, 10 + i) for i in range(50)])
    _same(cache, tmp_path)
    assert cache.lines_read == 50
    _same(cache, tmp_path)
    assert cache.lines_read == 50  # 変わっていなければ読まない
    with (tmp_path / "metrics.jsonl").open("a", encoding="utf-8") as f:
        f.write("\n".join(_series(i, 100 + i) for i in range(5)) + "\n")
    _same(cache, tmp_path)
    assert cache.lines_read == 55  # 足した 5 行だけ


def test_a_half_written_last_line_is_read_once_it_is_complete(tmp_path: Path) -> None:
    cache = analysis.LatestPoints()
    whole = _series(1, 10)
    (tmp_path / "metrics.jsonl").write_text(_series(0, 5) + "\n" + whole[:40], encoding="utf-8")
    _same(cache, tmp_path)
    with (tmp_path / "metrics.jsonl").open("a", encoding="utf-8") as f:
        f.write(whole[40:] + "\n")
    _same(cache, tmp_path)
    assert {p.value for p in cache(tmp_path)} == {0, 1}


def test_a_last_line_without_a_newline_still_counts(tmp_path: Path) -> None:
    cache = analysis.LatestPoints()
    (tmp_path / "metrics.jsonl").write_text(_series(0, 5) + "\n" + _series(1, 10), encoding="utf-8")
    _same(cache, tmp_path)
    with (tmp_path / "metrics.jsonl").open("a", encoding="utf-8") as f:
        f.write("\n" + _series(2, 20) + "\n")
    _same(cache, tmp_path)


def test_rotated_and_rewritten_files_are_read_again(tmp_path: Path) -> None:
    cache = analysis.LatestPoints()
    write(tmp_path, "metrics.jsonl", [_series(i, 10 + i) for i in range(10)])
    _same(cache, tmp_path)
    # 回す：今のファイルは名前が変わり、新しい空のファイルから書き直す
    (tmp_path / "metrics.jsonl").rename(tmp_path / "metrics-2026-12-12T00-00-00.000.jsonl")
    write(tmp_path, "metrics.jsonl", [_series(i, 50 + i) for i in range(3)])
    _same(cache, tmp_path)
    # 同じ名前のまま、中身を書き換える（大きさが増えても、前に読んだところが変われば頭から読む）
    write(tmp_path, "metrics.jsonl", [_series(i + 7, 90 + i) for i in range(20)])
    _same(cache, tmp_path)
    (tmp_path / "metrics-2026-12-12T00-00-00.000.jsonl").unlink()
    _same(cache, tmp_path)


def test_quality_and_evaluation_use_the_shared_cache(tmp_path: Path) -> None:
    write(tmp_path, "metrics.jsonl", [_series(i, 10 + i) for i in range(4)])
    before = analysis.LATEST.lines_read
    analysis.quality(tmp_path, product="todo", task_ids=set())
    analysis.evaluation(tmp_path, product="todo")
    analysis.quality(tmp_path, product="todo", task_ids=set())
    assert analysis.LATEST.lines_read - before == 4


def test_external_scores_are_reread_only_on_change(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(tmp_path, "traces.jsonl", [trace_line([[external("judge.readability", 4, "c1")]])])
    calls: list[int] = []
    real = analysis._read_external

    def counted(paths: list[str]) -> list[tuple[str, dict[str, analysis.Value]]]:
        calls.append(1)
        return real(paths)

    monkeypatch.setattr(analysis, "_read_external", counted)
    assert len(analysis.external_results(tmp_path)) == 1
    assert len(analysis.external_results(tmp_path)) == 1
    assert len(calls) == 1  # 変わっていなければ読み直さない
    with (tmp_path / "traces.jsonl").open("a", encoding="utf-8") as f:
        f.write(trace_line([[external("judge.readability", 2, "c2")]]) + "\n")
    assert len(analysis.external_results(tmp_path)) == 2
    assert len(calls) == 2
