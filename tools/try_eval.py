"""M15 の確かめ（#117）：評価の実験の器を、作り物の役で Mac の上で通す。利用枠は使わない。

  uv run python tools/try_eval.py

最初のセット（starter@v1）を、設定 baseline（正しく解く台本）と sloppy（見えるテストだけ通す台本）で解かせ、
隠した受け入れテストの点と関門の甘さに差が出ることと、
LLM の採点役（作り物の答え）が点を付けることを確かめる。手元の git だけで動き、GitHub には触れない。

結果はすべて runs/M15-eval/ に残す（人に画面の出力を写してもらわない）。
  checks.json   合否と、確かめたこと
  root/         実験の置き場（root/experiments/<ID>/results.json）
  error.txt     途中で止まったときの、止まった場所（traceback）
"""

import json
import shutil
import sys
import traceback
from pathlib import Path

from application_creator.core.evaluation import ExperimentResults, ProblemResult
from application_creator.evaluation.harness import run_experiment
from application_creator.evaluation.inline import InlineChecker
from application_creator.evaluation.suites import DEFAULT_EVALS

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M15-eval"
SUITE = "starter@v1"
CONFIGS = ["baseline", "sloppy"]


def judge(results: ExperimentResults) -> dict[str, bool]:
    """確かめたことと合否。"""
    good = [r for r in results.results if r.config == "baseline"]
    sloppy = [r for r in results.results if r.config == "sloppy"]
    return {
        "どの問題も、どちらの設定でも解いた": len(good) == len(sloppy) == 3,
        "どれも人の手を借りずにマージまで行った": all(r.outcome == "merged" for r in good + sloppy),
        "baseline は受け入れテストに全部通った": all(r.scores.hidden_tests == 1.0 for r in good),
        "sloppy は受け入れテストのどこかで落ちた": bool(sloppy) and all(r.scores.hidden_tests < 1.0 for r in sloppy),
        "sloppy は関門の甘さ（gate_leak）が 1": bool(sloppy) and all(r.scores.gate_leak == 1 for r in sloppy),
        "設定のバージョンが分かれた": results.configs.get("baseline") != results.configs.get("sloppy"),
        "LLM の採点役（作り物）がどの回にも点を付けた": all(r.judge is not None for r in good + sloppy),
        "LLM の点も baseline のほうが高い": _judge_total(good) > _judge_total(sloppy),
    }


def _judge_total(rows: list[ProblemResult]) -> int:
    return sum(sum(r.judge.scores().values()) for r in rows if r.judge is not None)


def main() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    try:
        results = run_experiment(
            evals=DEFAULT_EVALS,
            suite=SUITE,
            configs=CONFIGS,
            root=OUT / "root",
            fake=True,
            backend=InlineChecker(),
            poll_s=0.05,
        )
    except Exception:
        (OUT / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        (OUT / "checks.json").write_text(json.dumps({"ok": False}, ensure_ascii=False), encoding="utf-8")
        return 1
    checks = judge(results)
    report = {
        "ok": all(checks.values()),
        "checks": checks,
        "results": str(OUT / "root" / "experiments" / results.experiment_id / "results.json"),
        "scores": [
            {"problem": r.problem, "config": r.config, "outcome": r.outcome, **r.scores.model_dump()}
            for r in results.results
        ],
    }
    (OUT / "checks.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
