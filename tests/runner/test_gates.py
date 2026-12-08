"""設計物の形の検査（validate）とレビュー（review）のゲート（基本設計書 7 節）。作り物の役で動かす。"""

import json
from pathlib import Path

from application_creator.adapters.state import StateStore
from application_creator.core.feature import FINDINGS_SCHEMA
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.runner.loop import Runner
from tests.helpers import InlineExecutor, make_repo

AUTHOR = RoleSpec(name="要件定義役", writable=["docs/baton/*"])
REVIEWER = RoleSpec(name="要件レビュー役", writable=[], output_schema=FINDINGS_SCHEMA)
PATH = "docs/baton/F001/tasks.json"
GOOD = json.dumps({"feature_id": "F001", "tasks": [{"id": "T1", "title": "t", "acceptance": ["a"], "deps": []}]})
BAD = json.dumps({"feature_id": "F001", "tasks": [{"id": "T1", "title": "t", "acceptance": ["a"], "deps": ["T7"]}]})


def findings(*musts: str) -> str:
    return json.dumps({"findings": [{"level": "must", "where": "tasks.json", "what": m} for m in musts]})


def run(tmp_path: Path, author: list[FakeAction], reviewer: list[FakeAction]) -> Runner:
    repo = make_repo(tmp_path / "repo")
    home = tmp_path / "home"
    task = TaskSpec(
        task_id="F001",
        nodes=[
            NodeSpec(name="requirements", role=AUTHOR, fake_script=author),
            NodeSpec(name="requirements-check", kind="validate", check="task_list", path=PATH, back_to="requirements"),
            NodeSpec(
                name="requirements-review", kind="review", role=REVIEWER, fake_script=reviewer, back_to="requirements"
            ),
        ],
    )
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[task]))
    runner = Runner(store=store, repo=repo, home=home, executor=InlineExecutor())
    runner.run()
    return runner


def w(content: str, until: int | None = None, since: int | None = None) -> FakeAction:
    return FakeAction(kind="write", path=PATH, content=content, until_attempt=until, from_attempt=since)


def out(content: str, until: int | None = None, since: int | None = None) -> FakeAction:
    return FakeAction(kind="output", content=content, until_attempt=until, from_attempt=since)


def test_a_broken_task_list_goes_back_with_the_problems(tmp_path: Path) -> None:
    r = run(tmp_path, [w(BAD, until=1), w(GOOD, since=2)], [out(findings())])
    assert r.store.tasks()[0].status == "done"
    assert [x.run_id for x in r.store.runs()] == [
        "F001-requirements",
        "F001-requirements-2",
        "F001-requirements-review",
    ]
    second = json.loads((r.home / "runs" / "F001-requirements-2" / "run.json").read_text(encoding="utf-8"))
    assert "T7" in second["prompt"]  # 検査の結果を渡して直させる


def test_must_findings_send_the_author_back_once(tmp_path: Path) -> None:
    r = run(tmp_path, [w(GOOD)], [out(findings("受け入れ条件が測れない"), until=1), out(findings(), since=2)])
    assert r.store.tasks()[0].status == "done"
    runs = [x.run_id for x in r.store.runs()]
    assert runs == [
        "F001-requirements",
        "F001-requirements-review",
        "F001-requirements-2",
        "F001-requirements-review-2",
    ]
    second = json.loads((r.home / "runs" / "F001-requirements-2" / "run.json").read_text(encoding="utf-8"))
    assert "受け入れ条件が測れない" in second["prompt"]


def test_reviews_that_never_settle_do_not_stop_the_feature(tmp_path: Path) -> None:
    r = run(tmp_path, [w(GOOD)], [out(findings("ずっと気に入らない"))])
    assert r.store.tasks()[0].status == "done"
    assert sum(1 for x in r.store.runs() if "review" in x.run_id) == 3
    assert r.store.progress("F001").notes == ["requirements-review：直らなかった指摘「tasks.json：ずっと気に入らない」"]


def test_a_reviewer_that_writes_files_fails_the_scope_check(tmp_path: Path) -> None:
    sneaky = [FakeAction(kind="write", path="docs/baton/F001/tasks.json", content=GOOD + "\n"), out(findings())]
    r = run(tmp_path, [w(GOOD)], sneaky)
    assert r.store.runs()[-1].verdict == "out_of_scope"
