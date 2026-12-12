"""クラウドのセッションの試し（tools/try_cloud.py）の、起こし方の読み取りと合否の付け方。"""

import json

from try_cloud import TASK_BRANCH, judge_result, parse_launch, prompt_for, wait_for_branch

SCHEMA = {
    "type": "object",
    "required": ["run_id", "status", "tests_passed"],
    "properties": {
        "run_id": {"type": "string"},
        "status": {"enum": ["implemented", "tests_wrong", "failed"]},
        "tests_passed": {"type": "boolean"},
    },
}


def test_the_prompt_names_the_task_branch_and_the_result_branch() -> None:
    prompt = prompt_for("claude/m19-try-1")
    assert TASK_BRANCH in prompt
    assert "claude/m19-try-1" in prompt
    assert "マージしない" in prompt


def test_a_json_launch_line_gives_the_session() -> None:
    out = 'noise\n{"ok": true, "session_id": "session_01", "url": "https://claude.ai/code/session_01"}\n'
    assert parse_launch(0, out, "") == {
        "started": True,
        "session_id": "session_01",
        "url": "https://claude.ai/code/session_01",
    }


def test_a_session_url_in_plain_text_is_enough() -> None:
    launch = parse_launch(0, "Created cloud session: https://claude.ai/code/session_0123abc\n", "")
    assert launch["started"] is True
    assert launch["session_id"] == "session_0123abc"


def test_a_refused_launch_keeps_the_reason() -> None:
    launch = parse_launch(1, "", "Error: --cloud is not supported in non-interactive mode")
    assert launch["started"] is False
    assert "non-interactive" in str(launch["error"])


def test_the_branch_is_seen_once_it_appears() -> None:
    answers = iter(["", "", "abc123\trefs/heads/claude/x\n"])
    clock = iter(range(0, 1000, 10))
    found = wait_for_branch(
        "claude/x", timeout_s=600, ls_remote=lambda _b: next(answers), now=lambda: next(clock), sleep=lambda _s: None
    )
    assert found == {"sha": "abc123", "waited_s": 30}


def test_a_branch_that_never_comes_times_out() -> None:
    clock = iter(range(0, 10000, 100))
    found = wait_for_branch(
        "claude/x", timeout_s=300, ls_remote=lambda _b: "", now=lambda: next(clock), sleep=lambda _s: None
    )
    assert found is None


def test_a_result_that_fits_the_schema_and_stays_in_bounds_passes() -> None:
    result = json.dumps({"run_id": "r", "status": "implemented", "tests_passed": True})
    checks = judge_result(SCHEMA, result, ["spike/calc.py", ".ac-task/result.json"], writable=["spike/"])
    assert all(checks.values())


def test_a_result_off_the_schema_fails() -> None:
    result = json.dumps({"run_id": "r", "status": "done"})
    checks = judge_result(SCHEMA, result, [".ac-task/result.json"], writable=["spike/"])
    assert not checks["result.json が JSON Schema に合う"]


def test_writing_outside_the_writable_places_fails() -> None:
    result = json.dumps({"run_id": "r", "status": "implemented", "tests_passed": True})
    checks = judge_result(SCHEMA, result, ["spike/calc.py", "src/x.py", ".ac-task/result.json"], writable=["spike/"])
    assert not checks["書いてよい場所の外を変えていない"]
