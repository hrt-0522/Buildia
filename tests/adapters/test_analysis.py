"""Collector のファイル（OTLP の JSON Lines）を DuckDB で読み、SLO を計算する（docs/slo.md、#114）。

ファイルは Collector の file 出力と同じ形の作り物。本物の Collector で書いたものは tests/integration/test_collector.py。
"""

import json
from pathlib import Path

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
