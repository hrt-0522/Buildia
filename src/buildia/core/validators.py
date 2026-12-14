"""設計物の形の検査（品質ゲート）。名前で呼ぶ。問題の一覧を返す（無ければ空）。"""

import json
from collections.abc import Callable
from pathlib import Path

from pydantic import ValidationError

from buildia.core.design_docs import documents_table, validate_documents
from buildia.core.feature import (
    COLLECTOR_FILE,
    CONTRACTS_WORKFLOW,
    DEPENDABOT_FILE,
    FILL_MARK,
    SIGNALS_WORKFLOW,
    SLO_WORKFLOW,
    ProjectInfo,
    TaskList,
    collector_template,
    contracts_fixed_part,
    report_job,
    slo_workflow,
)
from buildia.core.models import Model
from buildia.core.product_evals import (
    EVAL_BASELINE,
    EVAL_SUITE,
    EVALS_COMPARE,
    EVALS_WORKFLOW,
    EvalBaseline,
    EvalSuite,
    evals_compare_script,
    evals_fixed_part,
    suite_sha256,
)
from buildia.core.profiles import ProfileChoice, choice_problems, product_profile_problems


def _shape(model: type[Model]) -> Callable[[object], list[str]]:
    def check(data: object) -> list[str]:
        try:
            model.model_validate(data)
        except ValidationError as exc:
            return [f"{'.'.join(str(p) for p in e['loc']) or '全体'}：{e['msg']}" for e in exc.errors()]
        return []

    return check


CHECKS: dict[str, Callable[[object], list[str]]] = {
    "task_list": _shape(TaskList),
    "project": _shape(ProjectInfo),
    "project_adopted": _shape(ProjectInfo),
    "adopted_project": _shape(ProjectInfo),
    "profile_choice": _shape(ProfileChoice),
}


def _workflow(worktree: Path, rel: str, fixed_job: str, name: str) -> list[str]:
    """ひな形から写したワークフロー：あること、BATON_FILL が残っていないこと、決まった job がひな形のままであること。"""
    workflow = worktree / rel
    if not workflow.exists():
        return [f"{rel} が無い。ひな形を置き、BATON_FILL の場所を埋める"]
    text = workflow.read_text(encoding="utf-8")
    problems = []
    if FILL_MARK in text:
        problems.append(f"{rel} に {FILL_MARK} が残っている。プロダクトの道具を入れる手順を書く")
    if fixed_job not in text:
        problems.append(f"{rel} の {name} の job が、ひな形と違う。{name} はひな形のまま変えない")
    return problems


def _contracts(worktree: Path, data: object, adopted: bool) -> list[str]:
    """観測と API の約束の土台（M14）：contract_command、約束の検査のワークフロー、Collector の設定。

    取り込んだリポジトリ（adopted）では求めない。アプリのコードに観測を足すかは持ち主が決める（11.3 節）。
    ただし足したものは、新しいプロダクトと同じ形で確かめる。
    """
    command = data.get("contract_command") if isinstance(data, dict) else None
    workflow, collector = worktree / CONTRACTS_WORKFLOW, worktree / COLLECTOR_FILE
    if adopted and not (command or workflow.exists() or collector.exists()):
        return []
    problems = []
    if not command:
        problems.append("contract_command が空。観測と API の約束のテストを動かすコマンドを書く")
    problems += _workflow(worktree, CONTRACTS_WORKFLOW, contracts_fixed_part(), "api と freshness")
    if not collector.exists():
        problems.append(f"{COLLECTOR_FILE} が無い。Collector の設定をひな形のまま置く")
    elif collector.read_text(encoding="utf-8").strip() != collector_template().strip():
        problems.append(f"{COLLECTOR_FILE} が、ひな形と違う。ひな形のまま置く")
    return problems + _slo(worktree, adopted)


def _slo(worktree: Path, adopted: bool) -> list[str]:
    """SLO の予算の知らせから Issue を立てるワークフロー（M14）。ランナーが読むので、ひな形のまま置く。

    取り込んだリポジトリでは求めない（置いたら同じように検査する）。
    """
    workflow = worktree / SLO_WORKFLOW
    if not workflow.exists():
        return [] if adopted else [f"{SLO_WORKFLOW} が無い。ひな形のまま置く"]
    if workflow.read_text(encoding="utf-8").strip() != slo_workflow().strip():
        return [f"{SLO_WORKFLOW} が、ひな形と違う。ひな形のまま置く"]
    return []


def _foundation(worktree: Path, data: object, adopted: bool = False) -> list[str]:
    """土台役のひな形：E2E とベンチマークのコマンド、定期のシグナルのワークフロー、Dependabot の設定（M7）と、
    観測と API の約束の土台（M14）。

    取り込んだリポジトリ（adopted）では、Dependabot の設定と約束の土台を求めない。依存の更新と、アプリに観測を
    足すかは持ち主が決める（11.3 節）。
    """
    problems = []
    if isinstance(data, dict):
        problems += [
            f"{key} が空。定期のシグナルのワークフローが動かす"
            for key in ("e2e_command", "bench_command")
            if not data.get(key)
        ]
    problems += _workflow(worktree, SIGNALS_WORKFLOW, report_job(), "report")
    if not adopted and not (worktree / DEPENDABOT_FILE).exists():
        problems.append(f"{DEPENDABOT_FILE} が無い。プロダクトの依存の種類ごとに、週に 1 回の更新を書く")
    return problems + _contracts(worktree, data, adopted) + _evals(worktree, data, adopted)


def _json_file(worktree: Path, rel: str, model: type[Model]) -> tuple[list[str], Model | None]:
    path = worktree / rel
    if not path.exists():
        return [f"{rel} が無い"], None
    try:
        return [], model.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as exc:
        return [f"{rel}：{'.'.join(str(p) for p in e['loc']) or '全体'}：{e['msg']}" for e in exc.errors()], None


def _evals(worktree: Path, data: object, adopted: bool) -> list[str]:
    """AI を使うプロダクトの評価の土台（M16、基本設計書 11.7 節）。uses_ai が true のときだけ見る。

    取り込んだリポジトリでは求めない（置いたら同じように検査する）。AI を使わないプロダクトは何も変わらない。
    """
    if not (isinstance(data, dict) and data.get("uses_ai")):
        return []
    pieces = (EVAL_SUITE, EVAL_BASELINE, EVALS_COMPARE, EVALS_WORKFLOW)
    if adopted and not (data.get("eval_command") or any((worktree / rel).exists() for rel in pieces)):
        return []
    problems = (
        [] if data.get("eval_command") else ["eval_command が空。評価の問題のセットを解かせて採点するコマンドを書く"]
    )
    suite_problems, suite = _json_file(worktree, EVAL_SUITE, EvalSuite)
    base_problems, base = _json_file(worktree, EVAL_BASELINE, EvalBaseline)
    problems += suite_problems + base_problems
    if isinstance(suite, EvalSuite) and isinstance(base, EvalBaseline):
        digest = suite_sha256((worktree / EVAL_SUITE).read_bytes())
        if (base.suite_version, base.suite_sha256) != (suite.version, digest):
            problems.append(
                f"{EVAL_BASELINE} が {EVAL_SUITE} と合わない。問題のセットを変えたら版を上げ、"
                f"python3 {EVALS_COMPARE} baseline で基準を作り直す"
            )
    compare = worktree / EVALS_COMPARE
    if not compare.exists():
        problems.append(f"{EVALS_COMPARE} が無い。比べる台本をひな形のまま置く")
    elif compare.read_text(encoding="utf-8") != evals_compare_script():
        problems.append(f"{EVALS_COMPARE} が、ひな形と違う。ひな形のまま置く")
    return problems + _workflow(worktree, EVALS_WORKFLOW, evals_fixed_part(), "評価から下")


ADOPTED_IMAGE = ".baton/Dockerfile"
WORKFLOWS = ".github/workflows"


def _adopted(worktree: Path) -> list[str]:
    """取り込んだリポジトリ（v1.9、11.3 節）：役のイメージと、CI のワークフローがあること。"""
    problems = []
    if not (worktree / ADOPTED_IMAGE).is_file():
        problems.append(f"{ADOPTED_IMAGE} が無い。このプロダクトの言語と道具を入れる")
    flows = worktree / WORKFLOWS
    if not flows.is_dir() or not [*flows.glob("*.yml"), *flows.glob("*.yaml")]:
        problems.append(f"{WORKFLOWS} に CI が無い。テストを動かす最小の CI を置く")
    # 32 本の文書の表を持っていれば（docs/documents.md か、Textbook Creator のように docs/README.md）、
    # 新しいプロダクトと同じ文書の型の検査を、読むだけで通す（M16）。表が無いリポジトリには求めない
    if documents_table(worktree) is not None:
        problems += validate_documents(worktree)
    return problems


def validate(check: str, worktree: Path, path: str) -> list[str]:
    target = worktree / path
    if not target.exists():
        return [f"{path} が無い"]
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"{path} が JSON として読めない：{exc}"]
    problems = [f"{path}：{p}" for p in CHECKS[check](data)]
    if check in ("project", "project_adopted"):
        problems += _foundation(worktree, data, adopted=check == "project_adopted")
        problems += product_profile_problems(worktree, data)
    if check == "profile_choice" and not problems:
        problems += choice_problems(ProfileChoice.model_validate(data), worktree)
    if check == "adopted_project":
        problems += _adopted(worktree)
    return problems
