"""tools/try_cloud_runner.py の合否の検査（M19 #197）。本物の予定タスクは受け口で動かす。"""

import importlib.util
from pathlib import Path

from buildia.core.models import RunRecord

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("try_cloud_runner", ROOT / "tools" / "try_cloud_runner.py")
assert spec
assert spec.loader
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def record(**extra: object) -> RunRecord:
    base: dict[str, object] = {
        "run_id": "r",
        "task_id": "t",
        "role": "試しの役",
        "verdict": "passed",
        "exit_code": 0,
        "changed_files": ["spike/runner_hello.py"],
        "out_of_scope": [],
        "outcomes": [],
        "duration_s": 1,
        "structured": {"example_com_blocked": True, "pypi_reachable": True, "evidence": "x"},
        "executor": "cloud",
        "session_url": "https://claude.ai/code/cse_x",
    }
    return RunRecord.model_validate(base | extra)


def test_all_checks_pass_for_a_good_run() -> None:
    assert all(tool.judge(record(), []).values())


def test_reaching_an_unlisted_host_fails_the_try() -> None:
    bad = record(structured={"example_com_blocked": False, "pypi_reachable": True, "evidence": "200"})
    assert tool.judge(bad, [])["example.com は断られた"] is False


def test_leftover_branches_and_outside_changes_fail_the_try() -> None:
    checks = tool.judge(record(changed_files=["README.md"]), ["abc refs/heads/claude/r"])
    assert checks["変わったのは spike/ の中だけ"] is False
    assert checks["枝が片付いた"] is False


def test_the_prompt_asks_for_the_output_schema_fields() -> None:
    for field in tool.OUTPUT_SCHEMA["required"]:
        assert field in tool.PROMPT
