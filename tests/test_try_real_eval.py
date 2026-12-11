"""本物の役での最初の評価の実験（tools/try_real_eval.py、#165）の合否の付け方。"""

from typing import Any

from try_real_eval import judge, report

from application_creator.core.evaluation import ExperimentResults, Outcome, TestCounts, score


def judged(value: int) -> dict[str, object]:
    return {c: {"score": value, "reason": "r"} for c in ("requirements_fit", "readability", "design_consistency")}


def results(outcomes: dict[str, Outcome], fake: bool = False, judge_merged: bool = True) -> ExperimentResults:
    rows: list[dict[str, Any]] = []
    for config in ("baseline", "careful"):
        for problem in ("a", "b", "c"):
            outcome: Outcome = outcomes.get(f"{problem}/{config}", "merged")
            hidden = TestCounts(passed=5 if outcome == "merged" else 0, total=5)
            rows.append(
                {
                    "problem": problem,
                    "kind": "request",
                    "config": config,
                    "config_version": f"v-{config}",
                    "repeat": 1,
                    "outcome": outcome,
                    "hidden": hidden.model_dump(),
                    "scores": score(outcome, hidden, attempts=1, cost_usd=0, duration_s=1).model_dump(),
                    "trace_id": "0" * 32,
                    "folder": f"runs/{problem}/{config}/r1",
                    "judge": judged(4) if outcome == "merged" and judge_merged else None,
                }
            )
    return ExperimentResults.model_validate(
        {
            "experiment_id": "x",
            "suite": "starter@v1",
            "fake": fake,
            "started_at": 0,
            "ended_at": 1,
            "configs": {"baseline": "v-baseline", "careful": "v-careful"},
            "results": rows,
        }
    )


def test_a_full_real_run_passes() -> None:
    assert all(judge(results({})).values())


def test_a_fake_run_does_not_count() -> None:
    assert not judge(results({}, fake=True))["本物の役で回した"]


def test_a_merged_run_without_a_judge_score_fails() -> None:
    assert not judge(results({}, judge_merged=False))["マージまで行った回には、どれも LLM の点がある"]


def test_runs_that_stopped_are_scored_but_not_judged() -> None:
    checks = judge(results({"a/careful": "waiting_human"}))
    assert all(checks.values())


def test_the_report_says_whether_humans_can_rate_enough_runs(tmp_path: Any) -> None:
    out = report(results({"a/careful": "waiting_human", "b/careful": "waiting_human"}), tmp_path, [])
    assert out["ratable_runs"] == 4
    assert out["enough_for_human_ratings"] is False
    assert report(results({}), tmp_path, [])["enough_for_human_ratings"] is True
