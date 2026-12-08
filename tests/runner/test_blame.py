"""戻り道（#47）：実装役が「テストが誤り」と返したら、テスト作成役に戻して直させる。

M5 の 4 回目の Mac の確かめで、テストが誤っていた（pytest の一時フォルダの名前にテスト名の "total" が入り、
「total の行が無い」ことを確かめる判定が、正しい出力でも成り立たなかった）。実装役は正しく見抜いたが、
テストのフォルダを書けないので、同じ答えを 2 回返して止まった。

- 実装役は、構造化した出力で status を返す（implemented か tests_wrong）
- tests_wrong なら、ランナーは実装役の変更を捨て（実装の前に戻す）、知らせを付けてテスト作成役に戻す。
  そのあとは、テストが先に落ちるゲートからやり直す
- 戻すのは 2 回まで。超えたら人の確認待ち（実装役とテスト作成役が言い合いを続けないように）
- テストが本当に誤りかは、モデルに決めさせない。テスト作成役が直したテストを、ゲートと CI が確かめる
"""

import json
from pathlib import Path

from application_creator.adapters.state import StateStore
from application_creator.core.feature import IMPLEMENTATION_SCHEMA
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.runner.loop import Runner
from tests.helpers import InlineChecker, make_repo

TESTS = RoleSpec(name="テスト作成役", writable=["tests/*"])
IMPL = RoleSpec(name="実装役", writable=["src/*"], output_schema=IMPLEMENTATION_SCHEMA)
WRONG = {"status": "tests_wrong", "explanation": "判定が逆。right を求めるべき", "wrong_tests": ["tests/t.sh"]}
DONE = {"status": "implemented", "explanation": "src/a.txt に right を書いた", "wrong_tests": []}


def a(kind: str, until: int | None = None, since: int | None = None, **kw: str) -> FakeAction:
    return FakeAction(kind=kind, until_attempt=until, from_attempt=since, **kw)  # type: ignore[arg-type]


def run(tmp_path: Path, tests: list[FakeAction], impl: list[FakeAction]) -> Runner:
    task = TaskSpec(
        task_id="T1",
        nodes=[
            NodeSpec(name="tests", role=TESTS, fake_script=tests),
            NodeSpec(name="tests-fail", kind="tests_must_fail", command="sh tests/t.sh", back_to="tests"),
            NodeSpec(name="implement", role=IMPL, fake_script=impl, blame_to="tests"),
        ],
    )
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[task]))
    runner = Runner(store=store, repo=make_repo(tmp_path / "repo"), home=home, executor=InlineChecker())
    runner.run()
    return runner


def test_wrong_tests_go_back_to_the_test_writer_and_the_flow_starts_again(tmp_path: Path) -> None:
    tests = [
        a("write", until=1, path="tests/t.sh", content='test "$(cat src/a.txt)" = wrong\n'),
        # 2 回目：実装役の変更は捨ててある（実装の前からやり直す）
        a("bash", since=2, command="test ! -f src/a.txt"),
        a("write", since=2, path="tests/t.sh", content='test "$(cat src/a.txt)" = right\n'),
    ]
    impl = [
        a("write", path="src/a.txt", content="right"),
        a("output", until=1, content=json.dumps(WRONG)),
        a("output", since=2, content=json.dumps(DONE)),
    ]
    r = run(tmp_path, tests, impl)
    assert r.store.tasks()[0].status == "done"
    ids = [x.run_id for x in r.store.runs()]
    assert ids == ["T1-tests", "T1-tests-fail", "T1-implement", "T1-tests-2", "T1-tests-fail-2", "T1-implement-2"]
    second = json.loads((r.home / "runs" / "T1-tests-2" / "run.json").read_text(encoding="utf-8"))
    assert "判定が逆。right を求めるべき" in second["prompt"]
    assert "tests/t.sh" in second["prompt"]


def test_going_back_is_limited(tmp_path: Path) -> None:
    tests = [a("write", path="tests/t.sh", content='test "$(cat src/a.txt)" = wrong\n')]
    impl = [a("write", path="src/a.txt", content="right"), a("output", content=json.dumps(WRONG))]
    r = run(tmp_path, tests, impl)
    state = r.store.tasks()[0]
    assert state.status == "waiting_human"
    assert "テストの誤り" in r.store.progress("T1").reason
    assert [x.run_id for x in r.store.runs()].count("T1-tests-3") == 1  # 2 回戻した
    assert "T1-tests-4" not in [x.run_id for x in r.store.runs()]


def test_an_implemented_report_goes_on_as_before(tmp_path: Path) -> None:
    tests = [a("write", path="tests/t.sh", content='test "$(cat src/a.txt)" = right\n')]
    impl = [a("write", path="src/a.txt", content="right"), a("output", content=json.dumps(DONE))]
    r = run(tmp_path, tests, impl)
    assert r.store.tasks()[0].status == "done"
    assert len(r.store.runs()) == 3
