"""AI を使うプロダクトの評価の土台（M16、基本設計書 11.7 節）。

基本設計書でプロダクトが AI のモデルを使うと決めたら、土台役は `docs/baton/project.json` に `uses_ai: true` と
`eval_command` を書き、次のものを置く。形はここで決め、形の検査（project-check）がプログラムで確かめる。

- 問題のセット `evals/suite.json`（EvalSuite）。版を持つ。一度使った版は書き換えない
- 基準 `evals/baseline.json`（EvalBaseline）。モデルごとの項目の平均と、ゆとり
- 比べる台本 `.baton/evals_compare.py`（core/evals_compare.py をそのまま写す。標準ライブラリだけ）
- 回帰のワークフロー `.github/workflows/baton-evals.yml`（ひな形は core/baton-evals.yml。BATON_FILL だけ埋める）

eval_command は問題を解かせて採点し、`evals/results.jsonl` に 1 行 1 つの評価の記録（EvalResult。
`gen_ai.evaluation.result` の形）を書く。合否は比べる台本が決める。LLM の採点役の点は参考で、比べない。
"""

import hashlib
import re
from importlib.resources import files
from typing import Literal

from pydantic import ConfigDict, Field, JsonValue, model_validator

from application_creator.core.models import Model

EVAL_SUITE = "evals/suite.json"
EVAL_BASELINE = "evals/baseline.json"
EVAL_RESULTS = "evals/results.jsonl"
EVALS_COMPARE = ".baton/evals_compare.py"
EVALS_WORKFLOW = ".github/workflows/baton-evals.yml"
METRIC = r"^[a-z][a-z0-9_]{0,63}$"
FIXED_FROM = "      - name: 評価（問題のセットを解かせて採点する）"


class EvalCase(Model):
    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    input: JsonValue = Field(description="モデルに渡すもの（文か、プロダクトの形の値）")
    expected: JsonValue = Field(default=None, description="期待する答え（機械で比べられるとき）")
    criteria: list[str] = Field(default_factory=list, description="受け入れの基準（言葉で。採点役が読む）")

    @model_validator(mode="after")
    def _check(self) -> "EvalCase":
        if self.expected is None and not self.criteria:
            raise ValueError(f"{self.id}：expected か criteria のどちらかを書く")
        return self


class EvalSuite(Model):
    """評価の問題のセット。版を上げずに書き換えると、基準の SHA-256 と合わなくなって比べられない。"""

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    version: int = Field(ge=1)
    description: str = ""
    cases: list[EvalCase] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self) -> "EvalSuite":
        ids = [c.id for c in self.cases]
        if dup := sorted({i for i in ids if ids.count(i) > 1}):
            raise ValueError(f"問題の id が重複している：{dup}")
        return self


class EvalBaseline(Model):
    """基準。モデルごとに、機械の採点の項目の平均（0〜1。大きいほど良い）を持つ。"""

    suite_version: int = Field(ge=1)
    suite_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    tolerance: float = Field(default=0.05, ge=0, le=1, description="これだけ下がるまでは、悪くなったとみなさない")
    models: dict[str, dict[str, float]] = Field(min_length=1, description="モデルの名前 → 項目 → 平均の点")

    @model_validator(mode="after")
    def _names(self) -> "EvalBaseline":
        for model, scores in self.models.items():
            if not scores:
                raise ValueError(f"{model}：項目が無い")
            if bad := [n for n in scores if not re.fullmatch(METRIC, n)]:
                raise ValueError(f"項目の名前は英小文字・数字・_（{bad}）")
        return self


class EvalAttributes(Model):
    """評価の記録の属性（観測の約束 3 と同じ名前）。プロダクトの言葉の属性（<名前>.*）も足してよい。"""

    model_config = ConfigDict(extra="allow", frozen=True, populate_by_name=True)

    name: str = Field(alias="gen_ai.evaluation.name", pattern=METRIC)
    score_value: float = Field(alias="gen_ai.evaluation.score.value")
    score_label: str = Field(default="", alias="gen_ai.evaluation.score.label")
    explanation: str = Field(default="", alias="gen_ai.evaluation.explanation")
    model: str = Field(alias="gen_ai.request.model", min_length=1)
    kind: Literal["machine", "llm_judge", "human"] = Field(
        default="machine",
        alias="app_creator.evaluator.kind",
        description="machine だけを基準と比べる。llm_judge と human は参考",
    )


class EvalResult(Model):
    """evals/results.jsonl の 1 行。"""

    event: Literal["gen_ai.evaluation.result"]
    case: str
    attributes: EvalAttributes


def evals_template() -> str:
    """回帰のワークフローのひな形。土台役は BATON_FILL の場所だけを埋める。"""
    return (files("application_creator.core") / "baton-evals.yml").read_text(encoding="utf-8")


def evals_fixed_part() -> str:
    """ひな形の、評価の step から最後まで（比べる・Issue を立てる）。土台役は変えない。"""
    template = evals_template()
    return template[template.index(FIXED_FROM) :]


def evals_compare_script() -> str:
    """比べる台本（.baton/evals_compare.py にそのまま写す）。"""
    return (files("application_creator.core") / "evals_compare.py").read_text(encoding="utf-8")


def suite_sha256(data: bytes) -> str:
    """問題のセットのファイルの SHA-256（比べる台本と同じ）。"""
    return hashlib.sha256(data).hexdigest()
