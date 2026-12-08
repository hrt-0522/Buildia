"""直しと機能の追加を分ける（M9、基本設計書 11.4 節）。

- 人が立てた Issue で、起票役が kind=feature と答えたら、Issue を要求書にして機能（F…）を要件定義から始める
- CI が立てた Issue（印のあるもの）は、いつも直し（改善項目）にする
- 機能のタスクがすべて終わったら、入口の Issue を閉じる
"""

from pathlib import Path

from application_creator.adapters.state import StateStore
from application_creator.core.improvement import ImprovementItem
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.runner.loop import Runner
from tests.helpers import InlineChecker, make_origin
from tests.runner.test_improvement import E2E_LOG, ITEM, PROJECT, SignalForge, make_improvement

FEATURE_ITEM = {**ITEM, "kind": "feature", "title": "ダークモードを足す"}
started: list[tuple[str, str, str]] = []


def fake_feature(feature_id: str, title: str, request: str) -> TaskSpec:
    """機能のグラフの代わり：1 つの役が 1 回動いて終わる（要件定義からの本物の流れは test_feature_flow）。"""
    started.append((feature_id, title, request))
    write = FakeAction(kind="write", path=f"docs/{feature_id}.md", content=request)
    return TaskSpec(
        task_id=feature_id,
        title=title,
        nodes=[
            NodeSpec(name="requirements", role=RoleSpec(name="要件定義役", writable=["docs/*"]), fake_script=[write])
        ],
    )


def setup(tmp_path: Path, item: dict[str, object]) -> tuple[Runner, SignalForge]:
    files = {
        "src/calc.py": "def add(a, b):\n    return a - b\n",
        "tests/test_calc.py": "import sys\nsys.path.insert(0, 'src')\nfrom calc import add\n\n"
        "def test_add():\n    assert add(1, 2) == 3\n",
        "docs/baton/project.json": PROJECT,
    }
    origin, repo = make_origin(tmp_path, files)
    forge = SignalForge(origin, "python -m pytest -q")
    forge.pending_polls = 0
    home = tmp_path / "home"
    runner = Runner(
        store=StateStore(home / "state.db"),
        repo=repo,
        home=home,
        executor=InlineChecker(),
        forge=forge,
        poll_s=0.01,
        make_improvement=make_improvement(item),
        start_feature=fake_feature,
    )
    return runner, forge


def test_a_feature_request_starts_a_feature_and_closes_the_issue_when_done(tmp_path: Path) -> None:
    started.clear()
    r, forge = setup(tmp_path, FEATURE_ITEM)
    n = forge.open_signal("ダークモードがほしい", body="夜に見ると目が疲れるので、暗い色の画面がほしい")
    r.take_signals(force=True)
    r.run()
    [(feature_id, title, request)] = started
    assert feature_id == "F001"
    assert title == "ダークモードがほしい"
    assert "暗い色の画面がほしい" in request
    assert r.store.task_state("F001").status == "done"
    row = r.store.improvement(n)
    assert row is not None
    assert (row.verdict, row.task_id) == ("feature_done", "F001")
    assert not any(p["merged"] for p in forge.prs.values())  # 改善項目としては直さない
    comments = str(forge.issues[n]["comments"])
    assert "F001" in comments
    assert forge.issues[n]["open"] is False


def test_an_issue_made_by_ci_is_always_a_fix(tmp_path: Path) -> None:
    started.clear()
    r, forge = setup(tmp_path, FEATURE_ITEM)
    n = forge.open_signal("E2E が main で落ちた", E2E_LOG)
    r.take_signals(force=True)
    r.run()
    assert started == []
    row = r.store.improvement(n)
    assert row is not None
    assert (row.verdict, row.task_id) == ("new", "K001")
    assert any(p["merged"] for p in forge.prs.values())


def test_the_filer_says_fix_unless_told_otherwise() -> None:
    assert ImprovementItem.model_validate(ITEM).kind == "fix"


def test_the_feature_issue_stays_open_while_tasks_remain(tmp_path: Path) -> None:
    started.clear()
    r, forge = setup(tmp_path, FEATURE_ITEM)
    n = forge.open_signal("ダークモードがほしい", body="暗い色")
    r.take_signals(force=True)
    # 機能のグラフが展開したタスクの代わり。人の確認待ちで残っている
    left = TaskSpec(task_id="F001-T001", nodes=[NodeSpec(name="x", role=RoleSpec(name="実装役", writable=["src/*"]))])
    r.store.load_plan(Plan(plan_id="F001-tasks", tasks=[left]))
    r.store.go_to("F001-T001", 0, "waiting_human")
    r.run()
    assert r.store.task_state("F001").status == "done"
    assert forge.issues[n]["open"] is True
