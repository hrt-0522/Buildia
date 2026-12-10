"""作り物の役の台本（評価の器を確かめる。docs/evaluation.md の「比べる設定」）。

問題ごとの台本の元は、問題のフォルダの fake/<台本>/ にある。tests/ はテスト作成役が、solution/ は実装役が
そのまま書く。correct は正しく解き、sloppy は見えるテストだけを通す（隠したテストは落ちる）。
ほかの役（要件定義・設計・土台・計画・起票）は、どの台本でも決まった最小のものを書く。
"""

import json
from pathlib import Path

from application_creator.core.config_diff import FakeVariant
from application_creator.core.feature import (
    COLLECTOR_FILE,
    CONTRACTS_WORKFLOW,
    DEPENDABOT_FILE,
    PROJECT_FILE,
    SIGNALS_WORKFLOW,
    SLO_WORKFLOW,
    collector_template,
    contracts_template,
    signals_template,
    slo_workflow,
)
from application_creator.core.models import FakeAction
from application_creator.core.plan import TaskSpec

Scripts = dict[str, list[FakeAction]]
FILL = "# BATON_FILL"


def write(path: str, content: str) -> FakeAction:
    return FakeAction(kind="write", path=path, content=content)


def output(data: object) -> FakeAction:
    return FakeAction(kind="output", content=json.dumps(data, ensure_ascii=False))


def foundation_files(test_command: str = "true", contract_command: str = "true") -> dict[str, str]:
    """土台役が作るもの（project.json、定期のシグナルと約束の検査のワークフロー、Collector の設定、
    Dependabot の設定）の、検査に通る形。"""
    project = {
        "test_command": test_command,
        "e2e_command": test_command,
        "bench_command": "true",
        "contract_command": contract_command,
    }
    return {
        PROJECT_FILE: json.dumps(project),
        SIGNALS_WORKFLOW: signals_template().replace(FILL, "# 道具を入れた"),
        CONTRACTS_WORKFLOW: contracts_template().replace(FILL, "# 道具を入れた"),
        COLLECTOR_FILE: collector_template(),
        SLO_WORKFLOW: slo_workflow(),
        DEPENDABOT_FILE: "version: 2\nupdates:\n  - package-ecosystem: pip\n    directory: /\n"
        "    schedule:\n      interval: weekly\n",
    }


def tree(folder: Path) -> dict[str, str]:
    """フォルダの中身（相対パス → 中身）。"""
    return {
        p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8")
        for p in sorted(folder.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts
    }


def with_fakes(task: TaskSpec, scripts: Scripts) -> TaskSpec:
    nodes = [n.model_copy(update={"fake_script": scripts[n.name]}) if n.name in scripts else n for n in task.nodes]
    return task.model_copy(update={"nodes": nodes})


def _solution(fake: Path, task_id: str) -> Scripts:
    """標準のタスクの台本：詳細設計 → テスト（fake/<台本>/tests）→ 実装（fake/<台本>/solution）。"""
    return {
        "design": [write(f"docs/baton/tasks/{task_id}/design.md", f"# 詳細設計書\n\n{task_id} を作る。\n")],
        "tests": [write(f"tests/{rel}", text) for rel, text in tree(fake / "tests").items()],
        "implement": [write(rel, text) for rel, text in tree(fake / "solution").items()],
        "sync": [],
    }


def request_flow(feature_id: str, title: str, test_command: str) -> Scripts:
    """機能のグラフの台本。タスクは 1 つ（T1）。土台は、見えるテストのコマンドが通る最小のもの。"""
    tasks = {"feature_id": feature_id, "tasks": [{"id": "T1", "title": title, "acceptance": ["要求書のとおり動く"]}]}
    folder = f"docs/baton/{feature_id}"
    return {
        "requirements": [
            write(f"{folder}/requirements.md", f"# 要件定義書\n\n## 要件\n\n1. {title}\n"),
            write(f"{folder}/tasks.json", json.dumps(tasks, ensure_ascii=False)),
        ],
        "requirements-review": [output({"findings": []})],
        "design": [write(f"{folder}/basic-design.md", "# 基本設計書\n\n```mermaid\nflowchart LR\n  A --> B\n```\n")],
        "design-review": [output({"findings": []})],
        "foundation": [
            write("tests/__init__.py", ""),
            write(
                "tests/test_smoke.py",
                "import unittest\n\n\nclass Smoke(unittest.TestCase):\n"
                "    def test_runs(self) -> None:\n        self.assertTrue(True)\n",
            ),
            write(
                ".github/workflows/ci.yml",
                f"on: [push, pull_request]\njobs:\n  test:\n    runs-on: ubuntu-latest\n"
                f"    steps:\n      - run: {test_command}\n",
            ),
            *(write(rel, text) for rel, text in foundation_files(test_command).items()),
        ],
        "sync": [],
        "plan": [output({"order": ["T1"], "stacks": [], "reason": "タスクは 1 つ"})],
    }


def request_task(task: TaskSpec, fake: Path) -> TaskSpec:
    return with_fakes(task, _solution(fake, task.task_id))


def issue_task(task: TaskSpec, fake: Path, title: str) -> TaskSpec:
    """改善項目の台本：起票役は直せるものとして答え、あとは標準のタスクと同じ。"""
    item = {
        "kind": "fix",
        "actionable": True,
        "title": title[:80],
        "reproduce": "Issue の例をテストにすると落ちる",
        "expected": "Issue の期待のとおりに動く",
        "scope": "不具合のあるファイルとそのテスト",
    }
    return with_fakes(task, {"file": [output(item)], **_solution(fake, task.task_id)})


# 採点役の作り物の答え。correct は高く、sloppy は低く付ける（画面で差が見えることを確かめるため）
JUDGE_SCORES: dict[FakeVariant, tuple[int, int, int]] = {"correct": (4, 4, 5), "sloppy": (2, 3, 2)}


def judge_script(variant: FakeVariant) -> list[FakeAction]:
    fit, readability, design = JUDGE_SCORES[variant]
    return [
        output(
            {
                "requirements_fit": {"score": fit, "reason": f"作り物の採点（{variant}）：要求との合い方"},
                "readability": {"score": readability, "reason": f"作り物の採点（{variant}）：読みやすさ"},
                "design_consistency": {"score": design, "reason": f"作り物の採点（{variant}）：設計書との食い違い"},
            }
        )
    ]
