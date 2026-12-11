"""画面のテストの準備：M2 の作り物の実行を 1 回動かした home を作る。"""

import os
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Page, sync_playwright

from application_creator.adapters import products
from application_creator.adapters.state import StateStore
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.core.products import ProductInfo, ProductRequest
from application_creator.runner.loop import Runner
from application_creator.server.keys import KeyStore
from tests.helpers import InlineExecutor, make_repo

ROLE = RoleSpec(name="実装役", writable=["src/*"])


def node(name: str, *actions: FakeAction) -> NodeSpec:
    return NodeSpec(name=name, role=ROLE, fake_script=list(actions))


PLAN = Plan(
    plan_id="F001",
    tasks=[
        TaskSpec(
            task_id="T1",
            nodes=[
                node("design", FakeAction(kind="write", path="src/a.py", content="a")),
                node(
                    "impl", FakeAction(kind="bash", command="echo 実装した"), FakeAction(kind="write", path="src/b.py")
                ),
            ],
        ),
        TaskSpec(
            task_id="T2",
            nodes=[
                node(
                    "impl",
                    FakeAction(kind="rate_limit", resets_in_s=0.5, until_attempt=1),
                    FakeAction(kind="write", path="src/c.py"),
                )
            ],
        ),
        TaskSpec(task_id="T3", nodes=[node("impl", FakeAction(kind="write", path="README.md", content="範囲の外"))]),
        TaskSpec(task_id="T4", deps=["T3"], nodes=[node("impl", FakeAction(kind="write", path="src/d.py"))]),
    ],
)


@pytest.fixture(scope="session")
def home(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("ui")
    repo = make_repo(root / "repo")
    home = root / "home"
    store = StateStore(home / "state.db")
    store.load_plan(PLAN)
    Runner(store=store, repo=repo, home=home, executor=InlineExecutor()).run()
    # 継続的改善の入口の仕分け（M7）
    store.add_improvement(5, "E2E が main で落ちた", "new", "test", "fp-e2e", task_id="T1")
    store.add_improvement(6, "E2E が main で落ちた（S3）", "emulator_unsupported", "emulator_unsupported", "fp-emu")
    store.add_improvement(7, "ベンチマークが基準より悪くなった", "duplicate", "test", "fp-e2e", related=5)
    (home / "runner.log").write_text("2026-11-16 02:00:00,000 INFO T1-design を起こす（実装役）\n", encoding="utf-8")
    return home


@pytest.fixture(scope="session")
def root(home: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """複数のプロダクトの置き場所（M8）。demo は上の home を使う。empty-app は登録したばかりで、まだ何も無い。"""
    root = tmp_path_factory.mktemp("root")
    products.register(
        root, ProductInfo(name="demo", title="試しのアプリ", repo_url="https://github.com/o/demo", created_at=1)
    )
    (products.home_of(root, "demo")).symlink_to(home, target_is_directory=True)
    products.register(root, ProductInfo(name="empty-app", title="空のアプリ", repo_url=None, created_at=2))
    products.post(root, ProductRequest(name="coming-app", title="作っているアプリ"))
    return root


@pytest.fixture(scope="module")
def page(base_url: str) -> Iterator[Page]:
    with sync_playwright() as p:
        try:
            # 手元に別の版の Chromium しか無いときは、その場所を渡せる
            browser = p.chromium.launch(executable_path=os.environ.get("APPLICATION_CREATOR_CHROMIUM") or None)
        except Exception as exc:
            if os.environ.get("APPLICATION_CREATOR_REQUIRE_BROWSER") == "1":
                raise
            pytest.skip(f"Chromium が使えない：{exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        yield page
        browser.close()


def log_in(page: Page, base_url: str, root: Path) -> None:
    """画面と同じ手順でログインする：受け口で作った鍵の URL（/login#<鍵>）を開く。"""
    secret, _ = KeyStore(root).create("画面のテスト", "screen", ["read", "operate", "admin"])
    origin = "{0.scheme}://{0.netloc}".format(urlsplit(base_url))
    page.goto(f"{origin}/login#{secret}")
    page.wait_for_url(f"{origin}/")
    assert secret not in page.url
