"""設定の直しの案と、本番の設定（docs/evaluation.md の「設定の直しの案と採用」、M17・#119）。

評価の実験の結果（results.json）から、基準の設定より良い設定を「案」にするかどうかを、機械の採点だけで
決める（合否はエージェントに判断させない）。LLM の採点役の点（judge.*）は読まない。

案を本番に入れる（採用する）のは人だけ。採用は adapters.proposals.adopt が <root>/config/active.json に
書く。このファイルは型と決まった手順だけを置き、ファイルには触れない。
"""

from statistics import fmean
from typing import Any, Literal

from pydantic import Field

from application_creator.core.config_diff import ConfigDiff, apply_diff
from application_creator.core.evaluation import SCORE_NAMES, ExperimentResults, ProblemResult
from application_creator.core.models import Model
from application_creator.core.telemetry import config_version

PROPOSAL_ID = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$"
ProposalStatus = Literal["proposed", "adopted", "rejected", "superseded", "rolled_back"]

# 案を決めるのに読む点（どれも機械の採点）。judge.* はここに入れない
PRIMARY = {"hidden_tests": "higher", "merged": "higher", "attempts": "lower", "stopped_for_human": "lower"}
GUARDS = ("hidden_tests", "gate_leak")  # 問題ごとに、1 つでも悪くなったら案にしない
BUDGET = ("cost_usd", "duration_s")
READ_SCORES = frozenset(PRIMARY) | frozenset(GUARDS) | frozenset(BUDGET)
assert set(SCORE_NAMES) >= READ_SCORES


class ProposalPolicy(Model):
    """案にする決まり（しきい値）。変えたら version を上げる（案に残す）。"""

    version: str = "policy-1"
    rate_margin: float = Field(
        default=0.05, ge=0, description="割合の点（受け入れテスト・マージ・人の確認待ち）の差の下限"
    )
    attempts_margin: float = Field(default=0.5, ge=0, description="試行の数の平均の差の下限")
    max_cost_ratio: float = Field(default=1.5, ge=1, description="額の平均は、基準の何倍までよいか")
    cost_slack_usd: float = Field(default=0.0, ge=0, description="額の上限に足す余り（基準が 0 のときのため）")
    max_duration_ratio: float = Field(default=1.5, ge=1, description="時間の平均は、基準の何倍までよいか")
    duration_slack_s: float = Field(default=60.0, ge=0, description="時間の上限に足す余り（短い回のぶれのため）")
    min_problems: int = Field(default=1, ge=1, description="両方の設定で解いた問題の数の下限")


DEFAULT_POLICY = ProposalPolicy()


class ScoreMeans(Model):
    """点の平均（差のときは、案 − 基準）。"""

    hidden_tests: float
    merged: float
    attempts: float
    stopped_for_human: float
    gate_leak: float
    cost_usd: float
    duration_s: float


class ProblemEvidence(Model):
    problem: str
    runs: int = Field(ge=1, description="設定ごとに解いた回の数（くり返し）")
    baseline: ScoreMeans
    candidate: ScoreMeans
    delta: ScoreMeans


class Evidence(Model):
    """案の根拠：問題ごとの点と差、全体の平均、良くなった点の名前。"""

    problems: list[ProblemEvidence]
    baseline: ScoreMeans
    candidate: ScoreMeans
    delta: ScoreMeans
    improved: list[str] = Field(description="基準より決まった差を超えて良くなった主な点")


class Judgement(Model):
    proposable: bool
    reasons: list[str] = Field(description="案にしない理由（案にするなら空）")
    evidence: Evidence | None


class Proposal(Model):
    """設定の直しの案 1 つ（<root>/proposals/<ID>.json）。"""

    id: str = Field(pattern=PROPOSAL_ID)
    experiment_id: str
    suite: str = Field(description="問題のセットと版（<名前>@v<版>）")
    fake: bool = Field(description="作り物の役の実験から出た案か（本番の役の良し悪しは分からない）")
    created_at: float
    policy: ProposalPolicy
    baseline: str = Field(description="基準にした設定の名前")
    baseline_version: str = Field(
        description="基準の設定を本番に当てたときの設定のバージョン。採用のとき今の本番と比べる"
    )
    candidate: str = Field(description="案の設定の名前（evals/configs/<名前>.json）")
    candidate_description: str = ""
    diff: ConfigDiff = Field(description="採用したら本番に当てる差分（コードの設定からの差分）")
    candidate_version: str = Field(description="採用したあとの本番の設定のバージョン")
    experiment_versions: dict[str, str] = Field(
        description="実験の中の設定のバージョン（基準と案。作り物の台本を含む）"
    )
    evidence: Evidence
    status: ProposalStatus = "proposed"
    decided_at: float | None = None
    decided_by: str | None = Field(default=None, description="決めた入口（今は api。鍵が入ったら鍵の名前）")
    note: str | None = Field(default=None, description="決めた人の短いメモ")


class ActiveConfig(Model):
    """本番の設定の差分（<root>/config/active.json）。無ければコードの設定のまま。書くのは人の採用だけ。"""

    name: str = Field(description="当てている設定の名前")
    diff: ConfigDiff
    proposal_id: str | None = Field(description="採用した案。巻き戻しで戻したときもその案")
    adopted_at: float
    decided_by: str
    previous: "ActiveConfig | None" = Field(default=None, description="1 つ前の本番の設定（巻き戻すときに使う）")
    rolled_back: bool = Field(default=False, description="巻き戻しで戻した設定か（もう 1 段は戻せない）")


class AuditEntry(Model):
    """本番の設定を変えた（または変えないと決めた）記録（<root>/config/audit.jsonl。1 行 1 つ、消さない）。"""

    at: float
    action: Literal["adopt", "reject", "rollback"]
    proposal_id: str | None
    decided_by: str
    from_version: str
    to_version: str
    note: str | None = None


EMPTY = ConfigDiff()


def production_config(snapshot: dict[str, Any], diff: ConfigDiff | None) -> dict[str, Any]:
    """本番の設定：コードの設定（roles.config_snapshot()）に、採用した差分を当てたもの（作り物の台本は入れない）。"""
    return apply_diff(snapshot, diff or EMPTY)


def production_version(snapshot: dict[str, Any], diff: ConfigDiff | None) -> str:
    return config_version(production_config(snapshot, diff))[0]


def _means(rows: list[ProblemResult]) -> ScoreMeans:
    values = {name: fmean(float(getattr(r.scores, name)) for r in rows) for name in ScoreMeans.model_fields}
    return ScoreMeans(**values)


def _minus(a: ScoreMeans, b: ScoreMeans) -> ScoreMeans:
    return ScoreMeans(**{k: getattr(a, k) - getattr(b, k) for k in ScoreMeans.model_fields})


def _improved(delta: ScoreMeans, policy: ProposalPolicy) -> list[str]:
    out = []
    for name, better in PRIMARY.items():
        margin = policy.attempts_margin if name == "attempts" else policy.rate_margin
        gain = getattr(delta, name) if better == "higher" else -getattr(delta, name)
        if gain > margin:
            out.append(name)
    return out


def _grouped(results: ExperimentResults, baseline: str, candidate: str) -> dict[str, dict[str, list[ProblemResult]]]:
    by: dict[str, dict[str, list[ProblemResult]]] = {baseline: {}, candidate: {}}
    for r in results.results:
        if r.config in by:
            by[r.config].setdefault(r.problem, []).append(r)
    return by


def _comparable(by: dict[str, dict[str, list[ProblemResult]]], baseline: str, candidate: str) -> list[str]:
    """同じ問題を同じ回数だけ解いたか。そろっていなければ、その理由。"""
    missing = [f"実験に {name} の結果が無い" for name in (baseline, candidate) if not by[name]]
    if missing:
        return missing
    if set(by[baseline]) != set(by[candidate]):
        return ["基準と案で、解いた問題がそろっていない"]
    return [
        f"{problem}：基準と案で、くり返しの回数がそろっていない"
        for problem in sorted(by[baseline])
        if len(by[baseline][problem]) != len(by[candidate][problem])
    ]


def _refusals(evidence: Evidence, policy: ProposalPolicy) -> list[str]:
    reasons = []
    if len(evidence.problems) < policy.min_problems:
        reasons.append(f"解いた問題が {len(evidence.problems)} つ（{policy.min_problems} つ以上要る）")
    for p in evidence.problems:
        if p.delta.hidden_tests < -1e-9:
            reasons.append(f"{p.problem}：受け入れテストの点が下がった")
        if p.delta.gate_leak > 1e-9:
            reasons.append(f"{p.problem}：関門の甘さが増えた")
    if not evidence.improved:
        reasons.append("主な点（受け入れテスト・マージ・試行・人の確認待ち）のどれも、決まった差を超えて良くならない")
    base, cand = evidence.baseline, evidence.candidate
    if cand.cost_usd > base.cost_usd * policy.max_cost_ratio + policy.cost_slack_usd + 1e-9:
        reasons.append("額の平均が、決まった幅を超えた")
    if cand.duration_s > base.duration_s * policy.max_duration_ratio + policy.duration_slack_s:
        reasons.append("時間の平均が、決まった幅を超えた")
    return reasons


def judge(
    results: ExperimentResults, baseline: str, candidate: str, policy: ProposalPolicy = DEFAULT_POLICY
) -> Judgement:
    """案にするかを、機械の採点だけで決める。

    同じ問題のセットの版で、どの問題でも受け入れテストの点が下がらず、関門の甘さが増えず、主な点の平均の
    どれかが決まった差を超えて良くなり、額と時間が決まった幅に収まるときだけ案にする。
    """
    by = _grouped(results, baseline, candidate)
    if reasons := _comparable(by, baseline, candidate):
        return Judgement(proposable=False, reasons=reasons, evidence=None)
    problems = []
    for problem in sorted(by[baseline]):
        b, c = _means(by[baseline][problem]), _means(by[candidate][problem])
        problems.append(
            ProblemEvidence(
                problem=problem, runs=len(by[baseline][problem]), baseline=b, candidate=c, delta=_minus(c, b)
            )
        )
    base_all = _means([r for rows in by[baseline].values() for r in rows])
    cand_all = _means([r for rows in by[candidate].values() for r in rows])
    delta = _minus(cand_all, base_all)
    evidence = Evidence(
        problems=problems, baseline=base_all, candidate=cand_all, delta=delta, improved=_improved(delta, policy)
    )
    reasons = _refusals(evidence, policy)
    return Judgement(proposable=not reasons, reasons=reasons, evidence=evidence)


def proposal_id(experiment_id: str, candidate: str) -> str:
    return f"{experiment_id}-{candidate}"
