"""役の PR と、プロダクトの文書の鮮度の検査（#158）。

docs/baton/ の設計物だけの変更は「文書を直した」に数えない。コードを変えて、プロダクトの文書（docs/ の下、
docs/baton/ を除く）を直さなかった役の PR は、CI の freshness で止まる。直さなくてよいときは、実装役が
構造化した出力の docs_unchanged に理由を書き、ランナーが PR の本文に「文書の変更なし：<理由>」を入れる。
ランナーが入れるのは、差分にコードがあり、プロダクトの文書が無いとき（freshness の job と同じ決まり）だけ。
"""

import json
from pathlib import Path

import yaml

from buildia.adapters.state import StateStore
from buildia.core.feature import contracts_template
from buildia.core.models import FakeAction, RoleSpec
from buildia.core.plan import NodeSpec, Plan, TaskSpec
from buildia.roles import feature_flow
from buildia.runner.loop import Runner, pr_body
from tests.helpers import FakeForge, InlineChecker, make_origin

IMPLEMENTER = RoleSpec(name="実装役", writable=["*"], protected=["tests", ".github", "docs/baton"])
REASON = "名前の小さな直しで、文書に書いた振る舞いは変わらない"


def w(path: str, content: str, since: int | None = None) -> FakeAction:
    return FakeAction(kind="write", path=path, content=content, from_attempt=since)


def report(docs_unchanged: str = "", since: int | None = None, until: int | None = None) -> FakeAction:
    data = {"status": "implemented", "explanation": "直した", "docs_unchanged": docs_unchanged}
    content = json.dumps(data, ensure_ascii=False)
    return FakeAction(kind="output", content=content, from_attempt=since, until_attempt=until)


def task(*impl: FakeAction) -> TaskSpec:
    designer = RoleSpec(name="詳細設計役", writable=["docs/baton/*"])
    return TaskSpec(
        task_id="T1",
        title="直す",
        nodes=[
            NodeSpec(name="design", role=designer, fake_script=[w("docs/baton/tasks/T1/design.md", "# 設計\n")]),
            NodeSpec(name="implement", role=IMPLEMENTER, fake_script=list(impl)),
            NodeSpec(name="pr", kind="pull_request"),
            NodeSpec(name="ci", kind="ci", back_to="implement"),
            NodeSpec(name="merge", kind="merge", back_to="ci"),
        ],
    )


def freshness_ci(tmp_path: Path) -> str:
    steps = yaml.safe_load(contracts_template())["jobs"]["freshness"]["steps"]
    script = tmp_path / "freshness.sh"
    script.write_text(steps[-1]["run"], encoding="utf-8")
    return f'BASE_SHA="$(git merge-base origin/main HEAD)" HEAD_REF=feature/x bash {script}'


def run(tmp_path: Path, spec: TaskSpec) -> tuple[Runner, FakeForge]:
    origin, repo = make_origin(tmp_path, {"src/app.py": "x = 1\n", "docs/design.md": "# 設計\n"})
    forge = FakeForge(origin, freshness_ci(tmp_path))
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="P", tasks=[spec]))
    runner = Runner(store=store, repo=repo, home=home, executor=InlineChecker(), forge=forge, poll_s=0.01)
    runner.run()
    return runner, forge


def test_a_code_only_change_without_a_reason_never_reaches_a_pr(tmp_path: Path) -> None:
    """理由の抜けは、PR と CI の前にランナーが見つけて実装役に戻す。2 回続けば人の確認待ち（#246）。"""
    runner, forge = run(tmp_path, task(w("src/app.py", "x = 2\n"), report()))
    (state,) = runner.store.tasks()
    assert state.status == "waiting_human"
    assert forge.prs == {}
    assert forge.ci_runs == []


def test_the_reason_from_the_implementer_goes_into_the_pr_body(tmp_path: Path) -> None:
    runner, forge = run(tmp_path, task(w("src/app.py", "x = 2\n"), report(REASON)))
    assert runner.store.tasks()[0].status == "done"
    (pr,) = forge.prs.values()
    assert pr["merged"]
    assert f"\n文書の変更なし：{REASON}" in pr["body"]


def test_a_missing_reason_goes_back_to_the_implementer_before_the_pr(tmp_path: Path) -> None:
    """1 回目は理由が無い。ランナーが PR の前に実装役へ戻し、2 回目の理由が最初の PR の本文に入る（#246）。

    本物の GitHub は、本文だけを直しても同じコミットの CI を動かし直さない。だから理由は最初の push までに要る。
    """
    impl = (w("src/app.py", "x = 2\n"), report("", until=1), report(REASON, since=2))
    runner, forge = run(tmp_path, task(*impl))
    assert runner.store.tasks()[0].status == "done"
    (pr,) = forge.prs.values()
    assert f"文書の変更なし：{REASON}" in pr["body"]
    assert len(forge.ci_runs) == 1


def test_no_reason_is_written_when_the_docs_were_changed(tmp_path: Path) -> None:
    impl = (w("src/app.py", "x = 2\n"), w("docs/design.md", "# 設計\n\nx は 2\n"), report(REASON))
    runner, forge = run(tmp_path, task(*impl))
    assert runner.store.tasks()[0].status == "done"
    (pr,) = forge.prs.values()
    assert "文書の変更なし" not in pr["body"]


def test_a_reason_is_one_line() -> None:
    body = pr_body("T1", "直す", 3, "1 行目\n2 行目")
    assert "\n文書の変更なし：1 行目 2 行目" in body
    assert pr_body("T1", "直す", 3, "") == "Buildia のタスク T1：直す\n\nCloses #3"


def test_the_feature_pr_carries_a_fixed_reason() -> None:
    """機能の PR は、要件と基本設計（docs/baton/<機能>/）と土台。決まった理由を持つ（コードだけのときに入る）。"""
    pr = next(n for n in feature_flow("F001", "t", "r").nodes if n.kind == "pull_request")
    assert pr.docs_note
    assert "docs/baton/F001/" in pr.docs_note
