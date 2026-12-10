"""設計物の形の検査（品質ゲート）。名前で呼ぶ。問題の一覧を返す（無ければ空）。"""

import json
from collections.abc import Callable
from pathlib import Path

from pydantic import ValidationError

from application_creator.core.feature import (
    COLLECTOR_FILE,
    CONTRACTS_WORKFLOW,
    DEPENDABOT_FILE,
    FILL_MARK,
    SIGNALS_WORKFLOW,
    SLO_WORKFLOW,
    ProjectInfo,
    TaskList,
    collector_template,
    freshness_job,
    report_job,
    slo_workflow,
)
from application_creator.core.models import Model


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
    problems += _workflow(worktree, CONTRACTS_WORKFLOW, freshness_job(), "freshness")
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
    return problems + _contracts(worktree, data, adopted)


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
    if check == "adopted_project":
        problems += _adopted(worktree)
    return problems
