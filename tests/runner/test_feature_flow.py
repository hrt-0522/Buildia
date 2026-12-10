"""M5 の完了の条件を、作り物の役と作り物の GitHub で通す：要求書 1 つ → 設計物と土台のマージ → 計画 →
依存のある複数のタスク（積むものも）→ すべて main にマージ。役の指示の出来は、Mac で本物の役で確かめる。
"""

import json
import subprocess
from pathlib import Path

from application_creator.adapters.state import StateStore
from application_creator.core.feature import ExecPlan, ProjectInfo, TaskList
from application_creator.core.models import FakeAction
from application_creator.core.plan import Plan, TaskSpec
from application_creator.roles import feature_flow, feature_tasks
from application_creator.runner.loop import Runner
from tests.helpers import FakeForge, InlineChecker, foundation_files, make_origin

REQUEST = "テキストを 2 つ読み、まとめて出したい。\n"
TEST_COMMAND = "sh tests/run.sh"
TASKS = {
    "feature_id": "F001",
    "tasks": [
        {"id": "T1", "title": "1 つ目", "acceptance": ["src/T1.txt がある"]},
        {"id": "T2", "title": "2 つ目", "acceptance": ["src/T2.txt がある"], "deps": ["T1"]},
        {"id": "T9", "title": "通し", "acceptance": ["全部ある"], "deps": ["T1", "T2"], "kind": "integration"},
    ],
}
# 実装役の答え。作り物のタスクは文書に書いた振る舞いを変えないので、直さない理由を書く（#158。PR の本文に入る）
IMPLEMENTED = {
    "status": "implemented",
    "explanation": "作った",
    "docs_unchanged": "作り物のタスク。文書に書いた振る舞いは変えない",
}
PLAN = {"order": ["T1", "T2", "T9"], "stacks": [{"task": "T2", "on": "T1"}], "reason": "T2 は T1 の上に積む"}


def w(path: str, content: str) -> FakeAction:
    return FakeAction(kind="write", path=path, content=content)


def out(data: object) -> FakeAction:
    return FakeAction(kind="output", content=json.dumps(data))


FEATURE_SCRIPTS = {
    "requirements": [
        w("docs/baton/F001/requirements.md", "# 要件定義書\n\n## 要件\n\n1. まとめて出す\n"),
        w("docs/baton/F001/tasks.json", json.dumps(TASKS, ensure_ascii=False)),
    ],
    "requirements-review": [out({"findings": []})],
    "design": [w("docs/baton/F001/basic-design.md", "# 基本設計書\n\n```mermaid\nflowchart LR\n  A --> B\n```\n")],
    "design-review": [out({"findings": []})],
    "foundation": [
        w("tests/run.sh", 'for f in tests/t_*.sh; do [ -e "$f" ] || continue; sh "$f" || exit 1; done\n'),
        w(".github/workflows/ci.yml", "on: [push]\n"),
        w(".baton/README.md", "土台\n"),
        *(w(rel, text) for rel, text in foundation_files(TEST_COMMAND).items()),
    ],
    "sync": [],
    "plan": [out(PLAN)],
}


def with_fakes(task: TaskSpec, scripts: dict[str, list[FakeAction]]) -> TaskSpec:
    nodes = [n.model_copy(update={"fake_script": scripts[n.name]}) if n.name in scripts else n for n in task.nodes]
    return task.model_copy(update={"nodes": nodes})


def build(feature_id: str, task_list: TaskList, plan: ExecPlan, project: ProjectInfo) -> list[TaskSpec]:
    specs = feature_tasks(feature_id, task_list, plan, project)
    out_specs = []
    for spec in specs:
        short = spec.task_id.split("-", 1)[1]
        check = (
            "test -f src/T1.txt && test -f src/T2.txt && test -f src/T9.txt"
            if short == "T9"
            else f"test -f src/{short}.txt"
        )
        scripts = {
            "design": [w(f"docs/baton/tasks/{spec.task_id}/design.md", f"# 詳細設計書\n\n{short} を作る。\n")],
            "tests": [w(f"tests/t_{short}.sh", check + "\n")],
            "implement": [w(f"src/{short}.txt", short), out(IMPLEMENTED)],
            "sync": [],
        }
        out_specs.append(with_fakes(spec, scripts))
    return out_specs


def show(origin: Path, path: str) -> str:
    return subprocess.run(
        ["git", "show", f"main:{path}"], cwd=origin, capture_output=True, text=True, check=True
    ).stdout


def test_one_request_goes_all_the_way_to_main(tmp_path: Path) -> None:
    origin, repo = make_origin(tmp_path, {"README.md": "# 試し\n"})
    forge = FakeForge(origin, TEST_COMMAND)
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    flow = with_fakes(feature_flow("F001", "まとめて出す", REQUEST), FEATURE_SCRIPTS)
    store.load_plan(Plan(plan_id="F001", tasks=[flow]))
    runner = Runner(
        store=store, repo=repo, home=home, executor=InlineChecker(), forge=forge, poll_s=0.01, build_tasks=build
    )
    runner.run()

    states = {t.task_id: (t.status, store.progress(t.task_id).reason) for t in store.tasks()}
    assert states == {k: ("done", "") for k in ("F001", "F001-T1", "F001-T2", "F001-T9")}
    assert all(p["merged"] and p["base"] == "main" for p in forge.prs.values())
    assert len(forge.prs) == 4
    assert not any(i["open"] for i in forge.issues.values())
    # 要求書・設計物・その HTML・土台・各タスクの成果が main にある
    assert show(origin, "docs/baton/F001/request.md") == REQUEST
    for path in (
        "docs/baton/site/F001/request.html",
        "docs/baton/site/F001/basic-design.html",
        "docs/baton/site/F001/tasks.html",
        "docs/baton/site/tasks/F001-T2.html",
        "docs/baton/project.json",
        "src/T1.txt",
        "src/T2.txt",
        "src/T9.txt",
        "tests/t_T9.sh",
    ):
        assert show(origin, path), path
    # T2 は T1 に積んで、T1 のマージを待たずに始めた
    first_t2 = next(r for r in store.runs() if r.task_id == "F001-T2")
    t1_pr = next(n for n, p in forge.prs.items() if p["branch"] == "feature/F001-T1")
    assert first_t2.started_at < forge.merged_at[t1_pr]
