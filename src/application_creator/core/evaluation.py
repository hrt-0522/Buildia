"""外からの採点の形（docs/evaluation.md、M15・#117）。

問題の定義（problem.json）・比べる設定（evals/configs/*.json）・採点と結果（results.json）の型と、
決まった手順（設定の差分を当てる・テストの数を読む・点を付ける）だけを置く。ファイルと git を扱うのは
application_creator.evaluation。
"""

import copy
import re
from typing import Any, Literal

from pydantic import Field

from application_creator.core.models import Model

NAME_PATTERN = r"^[a-z0-9][a-z0-9-]*$"
SUITE_REF = re.compile(r"^(?P<name>[a-z0-9][a-z0-9-]*)@v(?P<version>[1-9][0-9]*)$")
EVALUATOR_VERSION = "harness-1"  # 外からの採点のしかたの版（約束 3 の app_creator.evaluator.version）。変えたら上げる
JUDGE_PREFIX = "judge."  # LLM の採点役の点（参考）。後の PR で入る。名前は judge.<観点>

ProblemKind = Literal["request", "issue"]
FakeVariant = Literal["correct", "sloppy"]
Outcome = Literal["merged", "waiting_human", "timeout", "stuck"]


class Problem(Model):
    """問題 1 つ（<問題>/problem.json）。"""

    name: str = Field(pattern=NAME_PATTERN, description="問題の名前。フォルダの名前と同じ")
    kind: ProblemKind = Field(description="request：要求書から新しく作る／issue：既知の不具合の Issue を直す")
    title: str = Field(min_length=1, description="題。機能か Issue の名前になる")
    test_command: str = Field(
        min_length=1,
        description="プロダクトの（見える）テストのコマンド。request は要求書に書いたもの、issue は seed の"
        " project.json と同じもの。作り物の役の土台に使う",
    )
    accept_command: str = Field(
        min_length=1, description="受け入れテストを動かすコマンド。main の作業ツリーの根に hidden/ を写して動かす"
    )
    junit: str | None = Field(
        default=None, description="受け入れテストが書く JUnit XML（作業ツリーからの相対パス）。無ければ出力から数える"
    )
    timeout_s: float = Field(default=3600, gt=0, description="役が解く時間の上限（秒）")


class Limits(Model):
    max_attempts: int | None = Field(default=None, ge=1)
    max_rounds: int | None = Field(default=None, ge=1)


class ConfigDiff(Model):
    """本番の設定からの差分。空なら本番と同じ（baseline）。"""

    models: dict[Literal["default", "research"], str] = Field(
        default_factory=dict, description="モデルの差し替え（default：ふつうの役、research：調査役と起票役）"
    )
    limits: Limits = Field(default_factory=Limits, description="試行と周の上限")
    prompt_additions: dict[str, str] = Field(
        default_factory=dict, description="役の名前（実装役など）ごとに、指示の最後に足す文"
    )


class EvalConfig(Model):
    """比べる設定 1 つ（evals/configs/<名前>.json）。"""

    name: str = Field(pattern=NAME_PATTERN)
    description: str = ""
    diff: ConfigDiff = Field(default_factory=ConfigDiff)
    fake: FakeVariant = Field(
        default="correct", description="作り物の役で回すときの台本（correct：正しく解く／sloppy：見えるテストだけ通す）"
    )


def apply_diff(snapshot: dict[str, Any], diff: ConfigDiff, fake: FakeVariant | None = None) -> dict[str, Any]:
    """本番の設定（roles.config_snapshot()）に差分を当てたもの。設定のバージョンはこれから計算する。

    差分が空で fake も無ければ、本番と同じもの（同じバージョン）を返す。作り物の役で回すときは、台本も
    結果を左右するので入れる（同じ差分で台本が違う設定を、同じものとして数えないように）。
    """
    out = copy.deepcopy(snapshot)
    for key, model in diff.models.items():
        out["models"][key] = model
    for limit, value in diff.limits.model_dump(exclude_none=True).items():
        out["limits"][limit] = value
    if diff.prompt_additions:
        out["prompt_additions"] = dict(sorted(diff.prompt_additions.items()))
    if fake is not None:
        out["fake"] = fake
    return out


# 採点（docs/evaluation.md の「採点」）

SCORE_NAMES = ("hidden_tests", "merged", "attempts", "stopped_for_human", "gate_leak", "cost_usd", "duration_s")


class TestCounts(Model):
    passed: int = Field(ge=0)
    total: int = Field(ge=0)


class Scores(Model):
    hidden_tests: float = Field(ge=0, le=1, description="受け入れテストの合格の割合。マージまで行かなければ 0")
    merged: int = Field(ge=0, le=1)
    attempts: int = Field(ge=0, description="いちばん多く試行したタスクの試行の数")
    stopped_for_human: int = Field(ge=0, le=1)
    gate_leak: int = Field(ge=0, le=1, description="関門をすべて通って main に入ったのに、受け入れテストが落ちた")
    cost_usd: float = Field(ge=0)
    duration_s: float = Field(ge=0)


def score(outcome: Outcome, hidden: TestCounts | None, *, attempts: int, cost_usd: float, duration_s: float) -> Scores:
    merged = outcome == "merged"
    ratio = hidden.passed / hidden.total if hidden is not None and hidden.total else 0.0
    return Scores(
        hidden_tests=ratio if merged else 0.0,
        merged=int(merged),
        attempts=attempts,
        stopped_for_human=int(outcome == "waiting_human"),
        gate_leak=int(merged and ratio < 1.0),
        cost_usd=round(cost_usd, 6),
        duration_s=round(duration_s, 2),
    )


_UNITTEST_RAN = re.compile(r"^Ran (\d+) tests? in ", re.MULTILINE)
_UNITTEST_BAD = re.compile(r"^FAILED \((.*)\)\s*$", re.MULTILINE)
_PYTEST_PART = re.compile(r"(\d+) (passed|failed|error|errors)\b")
_JUNIT_SUITE = re.compile(r"<testsuite\b([^>]*)>")
_JUNIT_ATTR = re.compile(r'\b(tests|failures|errors|skipped)="(\d+)"')


def count_tests(output: str) -> TestCounts | None:
    """unittest か pytest の終わりの行から、合格の数と全部の数を読む。読めなければ None。"""
    ran = _UNITTEST_RAN.findall(output)
    if ran:
        total = int(ran[-1])
        bad = 0
        if found := _UNITTEST_BAD.findall(output):
            for part in found[-1].split(","):
                kind, _, n = part.strip().partition("=")
                if kind in ("failures", "errors", "unexpected_successes"):
                    bad += int(n)
        return TestCounts(passed=max(0, total - bad), total=total)
    lines = [line for line in output.splitlines() if " passed" in line or " failed" in line or " error" in line]
    if lines:
        parts = {kind: int(n) for n, kind in _PYTEST_PART.findall(lines[-1])}
        passed = parts.get("passed", 0)
        failed = parts.get("failed", 0) + parts.get("error", 0) + parts.get("errors", 0)
        if passed + failed:
            return TestCounts(passed=passed, total=passed + failed)
    return None


def junit_counts(xml: str) -> TestCounts | None:
    """JUnit XML の testsuite の数を足す（XML を解釈せず、属性だけを読む）。testsuite が無ければ None。"""
    total = bad = 0
    suites = _JUNIT_SUITE.findall(xml)
    if not suites:
        return None
    for attrs in suites:
        values = {k: int(v) for k, v in _JUNIT_ATTR.findall(attrs)}
        total += values.get("tests", 0) - values.get("skipped", 0)
        bad += values.get("failures", 0) + values.get("errors", 0)
    return TestCounts(passed=max(0, total - bad), total=max(0, total))


def hidden_counts(exit_code: int, output: str, junit: str | None) -> TestCounts:
    """受け入れテストの結果。JUnit があればそれ、無ければ出力、それも読めなければ終了コード（全部で 1 つ）。"""
    found = (junit_counts(junit) if junit is not None else None) or count_tests(output)
    if found is not None and found.total and not (exit_code != 0 and found.passed == found.total):
        return found
    # 数が読めないか、全部通ったと読めたのに終了コードが 0 でない（後片付けで落ちたなど）：終了コードだけで決める
    return TestCounts(passed=int(exit_code == 0), total=1)


# 結果（<root>/experiments/<ID>/results.json）


class ProblemResult(Model):
    problem: str
    kind: ProblemKind
    config: str
    config_version: str
    repeat: int = Field(ge=1)
    outcome: Outcome
    hidden: TestCounts
    scores: Scores
    trace_id: str
    folder: str = Field(description="この回の置き場（実験の置き場からの相対パス）")


class ExperimentResults(Model):
    experiment_id: str
    suite: str
    fake: bool
    started_at: float
    ended_at: float
    configs: dict[str, str] = Field(description="設定の名前 → 設定のバージョン")
    results: list[ProblemResult]
