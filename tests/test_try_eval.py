"""評価の器の確かめ（tools/try_eval.py）の合否の付け方。"""

from try_eval import judge

from application_creator.core.evaluation import ExperimentResults, TestCounts, score


def judged(score: int) -> dict[str, object]:
    return {c: {"score": score, "reason": "r"} for c in ("requirements_fit", "readability", "design_consistency")}


def results(sloppy_hidden: int, judge_scores: tuple[int, int] | None = (4, 2)) -> ExperimentResults:
    rows = []
    for config, passed in (("baseline", 5), ("sloppy", sloppy_hidden)):
        for problem in ("a", "b", "c"):
            hidden = TestCounts(passed=passed, total=5)
            rows.append(
                {
                    "problem": problem,
                    "kind": "request",
                    "config": config,
                    "config_version": f"v-{config}",
                    "repeat": 1,
                    "outcome": "merged",
                    "hidden": hidden.model_dump(),
                    "scores": score("merged", hidden, attempts=1, cost_usd=0, duration_s=1).model_dump(),
                    "trace_id": "0" * 32,
                    "folder": f"runs/{problem}/{config}/r1",
                    "judge": None
                    if judge_scores is None
                    else judged(judge_scores[0] if config == "baseline" else judge_scores[1]),
                }
            )
    return ExperimentResults.model_validate(
        {
            "experiment_id": "x",
            "suite": "starter@v1",
            "fake": True,
            "started_at": 0,
            "ended_at": 1,
            "configs": {"baseline": "v-baseline", "sloppy": "v-sloppy"},
            "results": rows,
        }
    )


def test_a_gap_between_the_configs_passes() -> None:
    assert all(judge(results(sloppy_hidden=3)).values())


def test_no_gap_fails() -> None:
    checks = judge(results(sloppy_hidden=5))
    assert [label for label, ok in checks.items() if not ok] == [
        "sloppy は受け入れテストのどこかで落ちた",
        "sloppy は関門の甘さ（gate_leak）が 1",
    ]


def test_the_judge_must_score_every_run_and_tell_the_configs_apart() -> None:
    checks = judge(results(sloppy_hidden=3, judge_scores=None))
    assert [label for label, ok in checks.items() if not ok] == [
        "LLM の採点役（作り物）がどの回にも点を付けた",
        "LLM の点も baseline のほうが高い",
    ]
