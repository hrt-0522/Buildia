"""マージしたら配達する（M23 #253、基本設計書 11.10）。

main にマージしたら、ランナーは main の最新を取り、`docs/baton/project.json` の型に配達の項目があれば、
その中身を配達先に置く。URL を Issue に書く。配達に失敗してもタスクは終わったまま（マージは済んでいる）で、
失敗を Issue に書く。型の無いプロダクト（取り込んだリポジトリ・型の前のもの）は配達しない。
"""

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from buildia.adapters.state import StateStore
from buildia.core.delivery import Delivered, DeliveryError
from buildia.core.models import FakeAction, RoleSpec
from buildia.core.plan import NodeSpec, Plan, TaskSpec
from buildia.core.profiles import ProfileDeploy, catalog
from buildia.runner.loop import Runner
from tests.helpers import FakeForge, InlineChecker, make_origin

IMPLEMENTER = RoleSpec(name="実装役", writable=["*"], protected=["tests", ".github", "docs/baton"])
PROFILE = next(p.ref for p in catalog() if p.name == "python-service")


@dataclass
class FakeDeliverer:
    fail: bool = False
    calls: list[tuple[str, str, int, int | None, str]] = field(default_factory=list)

    def deliver(
        self, product: str, source: Path, deploy: ProfileDeploy, commit: str, pr: int | None = None
    ) -> Delivered:
        self.calls.append((product, commit, deploy.port, pr, (source / "src/app.py").read_text()))
        if self.fail:
            raise DeliveryError("イメージを作れない")
        return Delivered(name=product, url=f"http://{product}.apps.localhost:8780")

    def remove(self, name: str) -> None:
        pass


def report() -> FakeAction:
    data = {"status": "implemented", "explanation": "直した", "docs_unchanged": "小さな直し"}
    return FakeAction(kind="output", content=json.dumps(data, ensure_ascii=False))


def task() -> TaskSpec:
    return TaskSpec(
        task_id="T1",
        title="直す",
        nodes=[
            NodeSpec(
                name="implement",
                role=IMPLEMENTER,
                fake_script=[FakeAction(kind="write", path="src/app.py", content="x = 2\n"), report()],
            ),
            NodeSpec(name="pr", kind="pull_request"),
            NodeSpec(name="ci", kind="ci", back_to="implement"),
            NodeSpec(name="merge", kind="merge", back_to="ci"),
        ],
    )


def run(tmp_path: Path, deliverer: FakeDeliverer, profile: str = PROFILE) -> tuple[Runner, FakeForge]:
    project = {"test_command": "true", "profile": profile}
    origin, repo = make_origin(
        tmp_path, {"src/app.py": "x = 1\n", "docs/baton/project.json": json.dumps(project), "docs/a.md": "# a\n"}
    )
    forge = FakeForge(origin, "true")
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="P", tasks=[task()]))
    runner = Runner(
        store=store,
        repo=repo,
        home=home,
        executor=InlineChecker(),
        forge=forge,
        poll_s=0.01,
        product="notes",
        deliverer=deliverer,
    )
    runner.run()
    return runner, forge


def _main(forge: FakeForge) -> str:
    return subprocess.run(
        ["git", "rev-parse", "main"], cwd=forge.origin, capture_output=True, text=True, check=True
    ).stdout.strip()


def test_main_is_delivered_after_the_merge(tmp_path: Path) -> None:
    deliverer = FakeDeliverer()
    runner, forge = run(tmp_path, deliverer)
    assert runner.store.tasks()[0].status == "done"
    (call,) = deliverer.calls
    product, commit, port, pr, app = call
    assert (product, port, pr) == ("notes", 8000, None)
    assert commit == _main(forge)  # マージしたあとの main
    assert app == "x = 2\n"  # 配達したのはマージした中身
    (issue,) = forge.issues.values()
    assert any("http://notes.apps.localhost:8780" in c for c in issue.get("comments", []))


def test_a_failed_delivery_does_not_undo_the_task(tmp_path: Path) -> None:
    deliverer = FakeDeliverer(fail=True)
    runner, forge = run(tmp_path, deliverer)
    assert runner.store.tasks()[0].status == "done"
    (issue,) = forge.issues.values()
    assert any("配達できなかった" in c and "イメージを作れない" in c for c in issue.get("comments", []))


def test_a_product_without_a_profile_is_not_delivered(tmp_path: Path) -> None:
    deliverer = FakeDeliverer()
    runner, _ = run(tmp_path, deliverer, profile="")
    assert runner.store.tasks()[0].status == "done"
    assert deliverer.calls == []


def test_a_profile_without_delivery_is_not_delivered(tmp_path: Path) -> None:
    deliverer = FakeDeliverer()
    runner, _ = run(tmp_path, deliverer, profile="python-service@v2")
    assert runner.store.tasks()[0].status == "done"
    assert deliverer.calls == []
