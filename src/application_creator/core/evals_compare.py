"""評価の結果を基準と比べる（Application Creator のひな形。1 文字も変えない。基本設計書 11.7 節）。

AI を使うプロダクトの .baton/evals_compare.py に、そのまま写す。Python の標準ライブラリだけで動く。

  python3 .baton/evals_compare.py check      # evals/results.jsonl を evals/baseline.json と比べる
  python3 .baton/evals_compare.py baseline   # 今の結果から、そのモデルの基準を書く（人が確かめてから入れる）
  python3 .baton/evals_compare.py hash       # 問題のセット（evals/suite.json）の SHA-256

結果の 1 行は gen_ai.evaluation.result の形：
  {"event": "gen_ai.evaluation.result", "case": "<問題の id>",
   "attributes": {"gen_ai.evaluation.name": "<項目>", "gen_ai.evaluation.score.value": <点>,
                  "gen_ai.request.model": "<モデル>", "app_creator.evaluator.kind": "machine"}}

- 比べるのは機械の採点（app_creator.evaluator.kind が machine か、無いもの）だけ。LLM の採点役（llm_judge）と
  人（human）の点は参考として出すだけで、基準にも合否にも使わない
- 基準は、モデルごとに項目の平均を持つ。平均が「基準 − ゆとり（tolerance）」を下回った項目があれば、悪くなった
- 基準の無いモデル（本物のモデルの初めての回など）は比べない。人が確かめて baseline で足す
- 問題のセットを書き換えたら（SHA-256 が基準と違う）、版を上げて基準を作り直すまで比べない

終わり方：0 は良い、1 は基準より悪くなった、2 は比べられない（ファイルが無い・形が違う・採点が足りない）。
悪くなった項目の名前は、GITHUB_OUTPUT があれば regressed=<名前,名前> として書く。
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path

SUITE = Path("evals/suite.json")
BASELINE = Path("evals/baseline.json")
RESULTS = Path("evals/results.jsonl")
EVENT = "gen_ai.evaluation.result"
NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")
MACHINE = "machine"
KINDS = (MACHINE, "llm_judge", "human")
DEFAULT_TOLERANCE = 0.05


class Unusable(Exception):
    """比べられない（終わり方 2）。"""


def suite_hash(path: Path = SUITE) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json(path: Path) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Unusable(f"{path} が無い") from None
    except json.JSONDecodeError as exc:
        raise Unusable(f"{path} が JSON として読めない：{exc}") from None
    if not isinstance(data, dict):
        raise Unusable(f"{path} の形が違う（オブジェクトでない）")
    return data


def load_suite(path: Path = SUITE) -> tuple[int, list[str]]:
    """問題のセットの版と、問題の id の一覧。"""
    data = _json(path)
    version, cases = data.get("version"), data.get("cases")
    if not isinstance(version, int) or not isinstance(cases, list) or not cases:
        raise Unusable(f"{path} の形が違う（version と cases が要る）")
    ids = [c.get("id") for c in cases if isinstance(c, dict)]
    if not all(isinstance(i, str) for i in ids) or len(ids) != len(cases):
        raise Unusable(f"{path} の問題に id が無い")
    return version, [str(i) for i in ids]


def load_results(cases: list[str], path: Path = RESULTS) -> tuple[str, dict[str, dict[str, list[float]]]]:
    """モデルの名前と、採点役の種類 → 項目 → 問題ごとの点。点は問題ごとに 1 つまで。

    機械の採点は、どの項目もすべての問題を採点している（一部だけ解いて点を上げない）。
    """
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        raise Unusable(f"{path} が無い。eval_command が結果を書いていない") from None
    models: set[str] = set()
    scores: dict[str, dict[str, dict[str, float]]] = {}
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
            attrs = item["attributes"]
            event, case = item["event"], item["case"]
            name, value = attrs["gen_ai.evaluation.name"], attrs["gen_ai.evaluation.score.value"]
            model, kind = attrs["gen_ai.request.model"], attrs.get("app_creator.evaluator.kind", MACHINE)
        except (json.JSONDecodeError, KeyError, TypeError):
            raise Unusable(f"{path} の {number} 行目が {EVENT} の形でない") from None
        if event != EVENT or not isinstance(name, str) or not NAME.fullmatch(name) or kind not in KINDS:
            raise Unusable(f"{path} の {number} 行目が {EVENT} の形でない（名前は英小文字・数字・_）")
        if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
            raise Unusable(f"{path} の {number} 行目の点が数でない")
        if not isinstance(model, str) or not model:
            raise Unusable(f"{path} の {number} 行目に gen_ai.request.model が無い")
        models.add(model)
        per_case = scores.setdefault(str(kind), {}).setdefault(name, {})
        if str(case) in per_case:
            raise Unusable(f"{path}：問題 {case} の {name} が 2 回ある")
        per_case[str(case)] = float(value)
    if len(models) != 1:
        raise Unusable(f"{path}：モデルが 1 つでない（{sorted(models) or 'なし'}）")
    for name, scored in scores.get(MACHINE, {}).items():
        if missing := [c for c in cases if c not in scored]:
            raise Unusable(f"{path}：{name} の採点が無い問題がある：{', '.join(missing)}")
        if extra := [c for c in scored if c not in cases]:
            raise Unusable(f"{path}：問題のセットに無い問題の採点がある：{', '.join(extra)}")
    (model,) = models
    return model, {kind: {name: list(v.values()) for name, v in by_name.items()} for kind, by_name in scores.items()}


def means(values: dict[str, list[float]]) -> dict[str, float]:
    return {name: round(sum(v) / len(v), 6) for name, v in sorted(values.items()) if v}


def _baseline() -> dict[str, object]:
    data = _json(BASELINE)
    models = data.get("models")
    tolerance = data.get("tolerance", DEFAULT_TOLERANCE)
    if not isinstance(models, dict) or not isinstance(tolerance, int | float):
        raise Unusable(f"{BASELINE} の形が違う（models と tolerance）")
    return data


def check() -> int:
    version, cases = load_suite()
    base = _baseline()
    if base.get("suite_version") != version or base.get("suite_sha256") != suite_hash():
        raise Unusable(
            f"{SUITE} が基準（{BASELINE}）を作ったときと違う。一度使った問題は書き換えない。"
            "直すなら version を上げ、baseline で基準を作り直す"
        )
    model, scores = load_results(cases)
    for kind in KINDS[1:]:
        if kind in scores:
            print(f"参考（{kind}。比べない）：{json.dumps(means(scores[kind]), ensure_ascii=False)}")
    models = base["models"]
    assert isinstance(models, dict)
    expected = models.get(model)
    if not isinstance(expected, dict):
        print(f"::warning::モデル {model} の基準がまだ無い。比べない。確かめたら baseline で基準を足す")
        return 0
    got = means(scores.get(MACHINE, {}))
    tolerance = float(base.get("tolerance", DEFAULT_TOLERANCE))  # type: ignore[arg-type]
    regressed = []
    for name, value in sorted(expected.items()):
        if name not in got:
            raise Unusable(f"基準の項目 {name} の機械の採点が無い（LLM の採点役の点は比べない）")
        mark = "下がった" if got[name] < float(value) - tolerance - 1e-9 else "良い"
        print(f"{name}：{got[name]}（基準 {value}、ゆとり {tolerance}）{mark}")
        if mark == "下がった":
            regressed.append(name)
    if regressed:
        output = os.environ.get("GITHUB_OUTPUT")
        if output:
            with open(output, "a", encoding="utf-8") as f:
                f.write(f"regressed={','.join(regressed)}\n")
        print(f"::error::評価が基準より悪くなった：{', '.join(regressed)}（モデル {model}）")
        return 1
    return 0


def write_baseline(tolerance: float) -> int:
    version, cases = load_suite()
    model, scores = load_results(cases)
    if MACHINE not in scores:
        raise Unusable("機械の採点が 1 つも無い。基準は機械の採点で作る")
    digest = suite_hash()
    old: dict[str, object] = {}
    if BASELINE.exists():
        old = _json(BASELINE)
    models = old.get("models") if old.get("suite_sha256") == digest else None
    kept = dict(models) if isinstance(models, dict) else {}
    kept[model] = means(scores[MACHINE])
    data = {"suite_version": version, "suite_sha256": digest, "tolerance": tolerance, "models": kept}
    BASELINE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{BASELINE} に、モデル {model} の基準を書いた")
    return 0


def main(argv: list[str]) -> int:
    command = argv[0] if argv else "check"
    try:
        if command == "check":
            return check()
        if command == "baseline":
            tolerance = float(argv[argv.index("--tolerance") + 1]) if "--tolerance" in argv else DEFAULT_TOLERANCE
            return write_baseline(tolerance)
        if command == "hash":
            print(suite_hash())
            return 0
    except Unusable as exc:
        print(f"::error::比べられない：{exc}")
        return 2
    print("使い方：evals_compare.py check | baseline [--tolerance 0.05] | hash", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
