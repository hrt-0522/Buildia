"""設計物の形の検査（品質ゲート）。名前で呼ぶ。問題の一覧を返す（無ければ空）。"""

import json
from collections.abc import Callable
from pathlib import Path

from pydantic import ValidationError

from application_creator.core.feature import (
    DEPENDABOT_FILE,
    FILL_MARK,
    SIGNALS_WORKFLOW,
    ProjectInfo,
    TaskList,
    report_job,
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


def _foundation(worktree: Path, data: object, dependabot: bool = True) -> list[str]:
    """土台役のひな形（M7）：E2E とベンチマークのコマンド、定期のシグナルのワークフロー、Dependabot の設定。

    取り込んだリポジトリ（dependabot=False）では、Dependabot の設定を求めない。依存の更新は持ち主が決める（11.3 節）。
    """
    problems = []
    if isinstance(data, dict):
        problems += [
            f"{key} が空。定期のシグナルのワークフローが動かす"
            for key in ("e2e_command", "bench_command")
            if not data.get(key)
        ]
    workflow = worktree / SIGNALS_WORKFLOW
    if not workflow.exists():
        problems.append(f"{SIGNALS_WORKFLOW} が無い。ひな形を置き、BATON_FILL の場所を埋める")
    else:
        text = workflow.read_text(encoding="utf-8")
        if FILL_MARK in text:
            problems.append(f"{SIGNALS_WORKFLOW} に {FILL_MARK} が残っている。プロダクトの道具を入れる手順を書く")
        if report_job() not in text:
            problems.append(f"{SIGNALS_WORKFLOW} の report の job が、ひな形と違う。report はひな形のまま変えない")
    if dependabot and not (worktree / DEPENDABOT_FILE).exists():
        problems.append(f"{DEPENDABOT_FILE} が無い。プロダクトの依存の種類ごとに、週に 1 回の更新を書く")
    return problems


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
        problems += _foundation(worktree, data, dependabot=check == "project")
    if check == "adopted_project":
        problems += _adopted(worktree)
    return problems
