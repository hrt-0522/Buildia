"""複数のプロダクトをまとめて動かす（M8、基本設計書 8.2・8.3 節、D7）。

- 登録したプロダクトごとにランナーを動かす。あとから登録したものも拾う
- 新しいプロダクトの依頼を受け、リポジトリを作って登録する。作れなければ inbox/products/bad/ に理由と移す
- 同時に動かすコンテナは、プロダクトの数によらず全体で 2 つまで
"""

import threading
import time
from pathlib import Path

from application_creator.adapters import products
from application_creator.adapters.state import StateStore
from application_creator.core.models import FakeAction, RoleSpec, RunRecord
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.core.products import ProductInfo, ProductRequest
from application_creator.runner.__main__ import build_fleet
from application_creator.runner.fleet import Fleet
from application_creator.runner.loop import Runner
from tests.helpers import InlineExecutor, make_repo


class FakeRunner:
    def __init__(self, name: str) -> None:
        self.name = name
        self.stop = threading.Event()
        self.started = threading.Event()

    def run(self, forever: bool = False) -> None:
        self.started.set()
        self.stop.wait()


def make_fleet(root: Path, runners: dict[str, FakeRunner], made: list[str], fail: set[str] | None = None) -> Fleet:
    def make_runner(info: ProductInfo, slots: threading.BoundedSemaphore) -> FakeRunner:
        runners[info.name] = FakeRunner(info.name)
        return runners[info.name]

    def create_repo(request: ProductRequest, repo: Path) -> str:
        if fail and request.name in fail:
            raise RuntimeError("GitHub に作れなかった")
        made.append(request.name)
        make_repo(repo)
        return f"https://github.com/o/{request.name}"

    return Fleet(root, make_runner=make_runner, create_repo=create_repo, now=lambda: 100.0)


def test_a_runner_runs_for_each_registered_product(tmp_path: Path) -> None:
    products.register(tmp_path, ProductInfo(name="one-app", title="1", repo_url=None, created_at=0))
    runners: dict[str, FakeRunner] = {}
    fleet = make_fleet(tmp_path, runners, [])
    fleet.step()
    assert runners["one-app"].started.wait(5)
    products.register(tmp_path, ProductInfo(name="two-app", title="2", repo_url=None, created_at=0))
    fleet.step()
    assert runners["two-app"].started.wait(5)
    fleet.step()
    assert sorted(runners) == ["one-app", "two-app"]  # 同じプロダクトに 2 つ起こさない
    fleet.shutdown()
    assert all(r.stop.is_set() for r in runners.values())


def test_a_new_product_request_creates_the_repository_and_registers_it(tmp_path: Path) -> None:
    products.post(tmp_path, ProductRequest(name="new-app", title="新しいアプリ"))
    runners: dict[str, FakeRunner] = {}
    made: list[str] = []
    fleet = make_fleet(tmp_path, runners, made)
    fleet.step()
    assert made == ["new-app"]
    [info] = products.listed(tmp_path)
    assert (info.name, info.title, info.repo_url, info.created_at) == (
        "new-app",
        "新しいアプリ",
        "https://github.com/o/new-app",
        100.0,
    )
    assert (products.repo_of(tmp_path, "new-app") / ".git").exists()
    assert products.pending(tmp_path) == []
    assert runners["new-app"].started.wait(5)
    fleet.shutdown()


def test_a_request_that_cannot_be_created_is_set_aside_with_the_reason(tmp_path: Path) -> None:
    products.post(tmp_path, ProductRequest(name="bad-app", title="t"))
    fleet = make_fleet(tmp_path, {}, [], fail={"bad-app"})
    fleet.step()
    assert products.listed(tmp_path) == []
    bad = tmp_path / "inbox" / "products" / "bad"
    assert "GitHub に作れなかった" in next(bad.glob("*.error.txt")).read_text(encoding="utf-8")
    assert not (tmp_path / "products" / "bad-app").exists()  # やり直せるように、半端な置き場所を残さない
    fleet.shutdown()


def test_the_fleet_writes_a_heartbeat(tmp_path: Path) -> None:
    fleet = make_fleet(tmp_path, {}, [])
    fleet.step()
    assert products.fleet_heartbeat(tmp_path) == 100.0
    fleet.shutdown()


class CountingExecutor(InlineExecutor):
    """全体で、同時にいくつのコンテナが動いているかを数える。"""

    lock = threading.Lock()
    active = 0
    peak = 0

    def __call__(self, spec, worktree, run_dir) -> RunRecord:  # type: ignore[no-untyped-def]
        cls = CountingExecutor
        with cls.lock:
            cls.active += 1
            cls.peak = max(cls.peak, cls.active)
        time.sleep(0.3)
        try:
            return super().__call__(spec, worktree, run_dir)
        finally:
            with cls.lock:
                cls.active -= 1


def test_containers_stay_within_two_across_products(tmp_path: Path) -> None:
    slots = threading.BoundedSemaphore(2)
    role = RoleSpec(name="実装役", writable=["src/*"])
    runners = []
    for name in ("a", "b"):
        repo = make_repo(tmp_path / name / "repo")
        tasks = [
            TaskSpec(
                task_id=f"T{i}",
                nodes=[
                    NodeSpec(
                        name="implement",
                        role=role,
                        fake_script=[FakeAction(kind="write", path=f"src/{i}.py", content="x = 1\n")],
                    )
                ],
            )
            for i in range(3)
        ]
        store = StateStore(tmp_path / name / "home" / "state.db")
        store.load_plan(Plan(plan_id="F001", tasks=tasks))
        runners.append(
            Runner(store=store, repo=repo, home=tmp_path / name / "home", executor=CountingExecutor(), slots=slots)
        )
    threads = [threading.Thread(target=r.run) for r in runners]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert all(t.status == "done" for r in runners for t in r.store.tasks())
    assert CountingExecutor.peak == 2


def test_the_fleet_command_runs_each_product_with_its_own_log(tmp_path: Path) -> None:
    """python -m application_creator.runner fleet --root：登録したプロダクトの inbox の計画を拾って動かし、
    そのプロダクトの記録（runner.log・state.db）は、そのプロダクトの home に残る。
    """
    root = tmp_path / "root"
    for name in ("one-app", "two-app"):
        products.register(root, ProductInfo(name=name, title=name, repo_url=None, created_at=0))
        make_repo(products.repo_of(root, name))
        inbox = products.home_of(root, name) / "inbox"
        inbox.mkdir(parents=True)
        write = FakeAction(kind="write", path=f"src/{name}.py", content="x = 1\n")
        task = TaskSpec(
            task_id="T1",
            nodes=[NodeSpec(name="implement", role=RoleSpec(name="実装役", writable=["src/*"]), fake_script=[write])],
        )
        (inbox / "P1.json").write_text(Plan(plan_id="P1", tasks=[task]).model_dump_json(), encoding="utf-8")
    fleet = build_fleet(root, executor="tests.helpers:InlineChecker", github=False, max_parallel=2, signal_poll_s=300)
    fleet.step()
    deadline = time.time() + 30

    def all_done() -> bool:
        stores = [StateStore(products.home_of(root, n) / "state.db") for n in ("one-app", "two-app")]
        return all(s.tasks() and all(t.status == "done" for t in s.tasks()) for s in stores)

    while time.time() < deadline and not all_done():
        time.sleep(0.2)
    fleet.shutdown()
    assert all_done()
    one = (products.home_of(root, "one-app") / "runner.log").read_text(encoding="utf-8")
    assert "inbox から計画 P1 を拾った" in one
    assert "two-app" not in one  # ほかのプロダクトの記録は混ざらない
    assert (products.home_of(root, "two-app") / "runner.log").exists()


def test_a_paused_product_is_stopped_and_not_restarted_until_resumed(tmp_path: Path) -> None:
    """止めるスイッチ（M9、基本設計書 8.3・11.5 節）。"""
    products.register(tmp_path, ProductInfo(name="one-app", title="1", repo_url=None, created_at=0))
    runners: dict[str, FakeRunner] = {}
    fleet = make_fleet(tmp_path, runners, [])
    fleet.step()
    first = runners["one-app"]
    assert first.started.wait(5)
    products.pause(tmp_path, "one-app", "人が止めた", at=1.0)
    fleet.step()
    assert first.stop.is_set()
    fleet.runners["one-app"][1].join(5)
    fleet.step()
    assert runners["one-app"] is first  # 止めている間は起こさない
    products.resume(tmp_path, "one-app")
    fleet.step()
    assert runners["one-app"] is not first
    assert runners["one-app"].started.wait(5)
    fleet.shutdown()


def test_a_paused_product_is_not_started_at_all(tmp_path: Path) -> None:
    products.register(tmp_path, ProductInfo(name="one-app", title="1", repo_url=None, created_at=0))
    products.pause(tmp_path, "one-app", "人が止めた", at=1.0)
    runners: dict[str, FakeRunner] = {}
    fleet = make_fleet(tmp_path, runners, [])
    fleet.step()
    assert runners == {}
    fleet.shutdown()
