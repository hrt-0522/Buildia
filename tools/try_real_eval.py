"""#165 の確かめ：本物の役で、最初の評価の実験を回す。Mac で動かす（Claude のプランの利用枠を使う。人が決めた）。

  uv run python tools/try_real_eval.py [--root <置き場所>]

最初のセット（starter@v1）の 3 問を、設定 baseline と careful（実装役に端の場合を確かめさせる）で 1 回ずつ解かせる。
置き場所は常駐と同じ（既定は application-creator-home）。
実験は <root>/experiments/<ID>/ に残り、常駐の画面の「評価」に出る。
人の採点は、その画面で付ける。同時に動かす役は 1 つ（常駐の fleet と合わせて 2 つまで）。
終わったら、機械の点で設定の直しの案を出す（案を出すだけ。本番の設定は人が採用するまで変わらない）。

結果はすべて runs/M17-real-eval/ に残す（人に画面の出力を写してもらわない）。
  checks.json   合否と、確かめたこと、回ごとの点
  error.txt     途中で止まったときの、止まった場所（traceback）
"""

import argparse
import json
import logging
import sys
import traceback
from pathlib import Path

from application_creator.core.evaluation import ExperimentResults
from application_creator.evaluation.__main__ import real_backend
from application_creator.evaluation.harness import run_experiment
from application_creator.evaluation.proposals import Considered, propose
from application_creator.evaluation.suites import DEFAULT_EVALS
from application_creator.runner.__main__ import LOG_FORMAT, start_collector, start_telemetry

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M17-real-eval"
DEFAULT_ROOT = Path.home() / "Private" / "Tech" / "Dev" / "application-creator-home"
SUITE = "starter@v1"
CONFIGS = ["baseline", "careful"]
PROBLEMS = 3


def judge(results: ExperimentResults) -> dict[str, bool]:
    """確かめたことと合否。点の良し悪しではなく、本物の実験が最後まで回り、採点がそろったかを見る。"""
    merged = [r for r in results.results if r.outcome == "merged"]
    return {
        "本物の役で回した": not results.fake,
        "どの問題も、どちらの設定でも解かせた": len(results.results) == PROBLEMS * len(CONFIGS),
        "設定のバージョンが分かれた": results.configs.get("baseline") != results.configs.get("careful"),
        "1 回以上マージまで行った": bool(merged),
        "マージまで行った回には、どれも LLM の点がある": all(r.judge is not None for r in merged),
    }


def report(results: ExperimentResults, root: Path, proposals: list[str]) -> dict[str, object]:
    checks = judge(results)
    merged = sum(r.outcome == "merged" for r in results.results)
    return {
        "ok": all(checks.values()),
        "checks": checks,
        "experiment_id": results.experiment_id,
        "results": str(root / "experiments" / results.experiment_id / "results.json"),
        "ratable_runs": merged,
        "enough_for_human_ratings": merged >= 5,  # 人の点が 5 つ以上で、LLM の点との一致が出る
        "proposals": proposals,
        "scores": [
            {
                "problem": r.problem,
                "config": r.config,
                "outcome": r.outcome,
                **r.scores.model_dump(),
                "judge": r.judge.scores() if r.judge else None,
            }
            for r in results.results
        ],
    }


def _considered(c: Considered) -> str:
    return f"{c.candidate}：案にした" if c.proposal else f"{c.candidate}：{'／'.join(c.judgement.reasons)}"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "error.txt").unlink(missing_ok=True)
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    try:
        start_collector(root)
        telemetry, _ = start_telemetry(root)
        backend, probe = real_backend(root)
        results = run_experiment(
            evals=DEFAULT_EVALS,
            suite=SUITE,
            configs=CONFIGS,
            root=root,
            fake=False,
            backend=backend,
            telemetry=telemetry,
            poll_s=5,
            max_parallel=1,
            memory_probe=probe,
        )
        considered = propose(root=root, evals=DEFAULT_EVALS, experiment_id=results.experiment_id, baseline="baseline")
        proposals = [
            f"{c.candidate}：{'案にした' if c.proposal else '／'.join(c.judgement.reasons)}" for c in considered
        ]
    except Exception:
        (OUT / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        (OUT / "checks.json").write_text(json.dumps({"ok": False}, ensure_ascii=False), encoding="utf-8")
        return 1
    out = report(results, root, proposals)
    (OUT / "checks.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
