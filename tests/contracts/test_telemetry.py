"""観測の約束 1〜3 の契約テスト（docs/observability.md の約束、#113）。

約束を変えるときは、ここが落ちる。名前を変えたら SCHEMA_VERSION を上げ、NAME_DIGESTS に足す。
"""

import hashlib
import json

import pytest
from pydantic import ValidationError

from application_creator.core import telemetry as t
from application_creator.roles import config_snapshot


def test_schema_url_carries_the_version() -> None:
    assert t.SCHEMA_URL.endswith(f"/{t.SCHEMA_VERSION}")


def test_the_name_list_matches_its_version() -> None:
    """名前の一覧を変えたのに、バージョンを上げていなければ落ちる。"""
    digest = hashlib.sha256("\n".join(sorted(t.NAMES)).encode()).hexdigest()[:12]
    assert t.NAME_DIGESTS[t.SCHEMA_VERSION] == digest


def test_the_metrics_of_m15_are_in_the_name_list() -> None:
    """#143：CI を待った時間・人の確認待ち・リードタイム・コンテナのメモリ・ディスクの空き（版 1.2.0）。"""
    assert t.SCHEMA_VERSION == "1.2.0"
    for name in (
        "app_creator.ci.duration",
        "app_creator.task.stopped_for_human",
        "app_creator.issue.lead_time",
        "app_creator.container.memory.max",
        "app_creator.disk.free",
        "app_creator.ci.result",
        "app_creator.fingerprint.kind",
        "app_creator.issue.kind",
        "app_creator.disk.location",
    ):
        assert name in t.NAMES, name
    assert "1.1.0" in t.NAME_DIGESTS  # 古い版の行は消さない


def test_names_are_unique_and_namespaced() -> None:
    assert len(t.NAMES) == len(set(t.NAMES))
    for name in t.NAMES:
        assert name.startswith(("app_creator.", "gen_ai.", "service.", "error.")), name


# 約束 1：バージョンの印


def test_a_stamp_becomes_attributes_without_empty_values() -> None:
    stamp = t.VersionStamp(product="todo", feature_id="F001", task_id="F001-T001", attempt=2, config_version="abc")
    assert stamp.attributes() == {
        "app_creator.product": "todo",
        "app_creator.feature.id": "F001",
        "app_creator.task.id": "F001-T001",
        "app_creator.attempt": 2,
        "app_creator.config.version": "abc",
    }


def test_a_stamp_needs_a_product() -> None:
    with pytest.raises(ValidationError):
        t.VersionStamp.model_validate({})


def test_the_attempt_starts_at_one() -> None:
    with pytest.raises(ValidationError):
        t.VersionStamp(product="todo", attempt=0)


def test_the_config_version_is_the_head_of_a_sha256_of_canonical_json() -> None:
    config = {"b": [1, 2], "a": "指示"}
    version, text = t.config_version(config)
    assert text == json.dumps(config, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    assert version == hashlib.sha256(text.encode()).hexdigest()[:12]


def test_the_config_version_does_not_depend_on_key_order() -> None:
    assert t.config_version({"a": 1, "b": 2})[0] == t.config_version({"b": 2, "a": 1})[0]
    assert t.config_version({"a": 1})[0] != t.config_version({"a": 2})[0]


# 約束 3：評価の記録


def test_a_gate_verdict_becomes_a_gen_ai_evaluation_result() -> None:
    result = t.EvaluationResult(
        name="ci",
        label="fail",
        explanation="tests failed",
        evaluator_kind="gate",
        evaluator_version="1",
        stamp=t.VersionStamp(product="todo", task_id="F001-T001", attempt=1),
    )
    assert t.EVALUATION_EVENT == "gen_ai.evaluation.result"
    assert result.attributes() == {
        "gen_ai.evaluation.name": "ci",
        "gen_ai.evaluation.score.label": "fail",
        "gen_ai.evaluation.explanation": "tests failed",
        "app_creator.evaluator.kind": "gate",
        "app_creator.evaluator.version": "1",
        "app_creator.product": "todo",
        "app_creator.task.id": "F001-T001",
        "app_creator.attempt": 1,
    }


def test_an_external_score_keeps_its_value() -> None:
    result = t.EvaluationResult(
        name="hidden_acceptance",
        score=0.75,
        label="pass",
        evaluator_kind="external",
        evaluator_version="2026-12",
        stamp=t.VersionStamp(product="todo"),
    )
    assert result.attributes()["gen_ai.evaluation.score.value"] == 0.75


def test_a_gate_label_is_one_of_pass_fail_human() -> None:
    with pytest.raises(ValidationError):
        t.EvaluationResult(
            name="ci", label="maybe", evaluator_kind="gate", evaluator_version="1", stamp=t.VersionStamp(product="x")
        )


def test_an_unknown_evaluator_kind_fails() -> None:
    with pytest.raises(ValidationError):
        t.EvaluationResult.model_validate(
            {
                "name": "ci",
                "label": "pass",
                "evaluator_kind": "llm",
                "evaluator_version": "1",
                "stamp": {"product": "x"},
            }
        )


# 文脈の引き継ぎ（W3C Trace Context）

TRACE = "0af7651916cd43dd8448eb211c80319c"
SPAN = "b7ad6b7169203331"


def test_a_traceparent_round_trips() -> None:
    header = t.format_traceparent(TRACE, SPAN)
    assert header == f"00-{TRACE}-{SPAN}-01"
    assert t.parse_traceparent(header) == (TRACE, SPAN)


@pytest.mark.parametrize(
    "bad",
    ["", "00-xyz-abc-01", f"00-{'0' * 32}-{SPAN}-01", f"00-{TRACE}-{'0' * 16}-01", f"ff-{TRACE}-{SPAN}-01"],
)
def test_a_broken_traceparent_is_ignored(bad: str) -> None:
    assert t.parse_traceparent(bad) is None


# 設定のバージョンに入れるもの


def test_the_config_snapshot_holds_what_changes_results() -> None:
    snap = config_snapshot()
    assert {"models", "roles", "skills", "design_docs", "limits"} <= set(snap)
    assert "implementer.md" in snap["roles"]
    assert "basic-design/SKILL.md" in snap["skills"]
    assert snap["limits"]["max_attempts"] >= 1
    json.dumps(snap)  # JSON にできる


def test_the_config_version_changes_when_an_instruction_changes() -> None:
    snap = config_snapshot()
    changed = {**snap, "roles": {**snap["roles"], "implementer.md": snap["roles"]["implementer.md"] + "x"}}
    assert t.config_version(snap)[0] != t.config_version(changed)[0]
