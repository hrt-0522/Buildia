"""評価の問題のセットを解かせて採点し、evals/results.jsonl に gen_ai.evaluation.result の形で書く。

exact_match（答えが expected と同じか）は機械の採点。politeness は LLM の採点役の点の代わり（参考。比べない）。
"""

import json
from pathlib import Path

from ai_sample.app import classify
from ai_sample.model import model_name

EVALS = Path(__file__).resolve().parent


def line(case: str, name: str, value: float, kind: str, explanation: str) -> str:
    attributes = {
        "gen_ai.evaluation.name": name,
        "gen_ai.evaluation.score.value": value,
        "gen_ai.evaluation.score.label": "pass" if value >= 1 else "fail",
        "gen_ai.evaluation.explanation": explanation,
        "gen_ai.request.model": model_name(),
        "app_creator.evaluator.kind": kind,
    }
    return json.dumps({"event": "gen_ai.evaluation.result", "case": case, "attributes": attributes}) + "\n"


def main() -> None:
    suite = json.loads((EVALS / "suite.json").read_text(encoding="utf-8"))
    out = []
    for case in suite["cases"]:
        got = classify(case["input"])
        hit = 1.0 if got == case["expected"] else 0.0
        out.append(line(case["id"], "exact_match", hit, "machine", f"答え {got}、期待 {case['expected']}"))
        out.append(line(case["id"], "politeness", 4.0, "llm_judge", "作り物の採点役"))
    (EVALS / "results.jsonl").write_text("".join(out), encoding="utf-8")


if __name__ == "__main__":
    main()
