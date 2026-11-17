"""ランナーを動かす：python -m baton.runner run --plan plan.json --repo <プロダクトのリポジトリ> --home <状態の置き場所>

記録はすべて home の下に残す（state.db、runs/、runner.log）。画面にも同じものを出す。
終了コード：すべてのタスクが終わったら 0、終わらないタスクが残ったら 1。
"""

import argparse
import importlib
import logging
import sys
from pathlib import Path

from baton.adapters import git
from baton.adapters.containers import vm_available_mb
from baton.adapters.github import GitHub
from baton.adapters.images import build_product_image, ensure_agent_image
from baton.adapters.keychain import CLAUDE_TOKEN_SERVICE, GITHUB_PAT_SERVICE, read_secret
from baton.adapters.state import StateStore
from baton.core.plan import Plan
from baton.runner.executors import DockerExecutor, Executor
from baton.runner.loop import Runner

DEFAULT_HOME = Path.home() / "Library" / "Application Support" / "baton"


def make_executor(name: str, plan: Plan, repo: Path) -> tuple[Executor, str | None]:
    """ノードを動かす道具と、使うイメージ。イメージはコードの版に合わせ、プロダクトの道具を足す。"""
    if name == "docker":
        real = any(node.kind == "agent" and node.fake_script is None for task in plan.tasks for node in task.nodes)
        aws = any(task.aws for task in plan.tasks)
        image = build_product_image(repo, base=ensure_agent_image(install_sdk=real, install_emulator=aws))
        return DockerExecutor(image, read_secret(CLAUDE_TOKEN_SERVICE) if real else None), image
    module, _, attr = name.partition(":")
    factory = getattr(importlib.import_module(module), attr)
    executor: Executor = factory()
    return executor, None


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m baton.runner")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="計画を最後まで（または止まるところまで）動かす")
    run.add_argument("--plan", type=Path, required=True)
    run.add_argument("--repo", type=Path, required=True)
    run.add_argument("--home", type=Path, default=DEFAULT_HOME)
    run.add_argument("--executor", default="docker", help="docker か、テスト用の module:attr")
    run.add_argument("--max-parallel", type=int, default=2)
    run.add_argument("--github", action="store_true", help="PR・CI・マージを本物の GitHub で行う（PAT はキーチェーン）")
    args = parser.parse_args(argv)

    args.home.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(args.home / "runner.log", encoding="utf-8"), logging.StreamHandler()],
    )
    plan = Plan.model_validate_json(args.plan.read_text(encoding="utf-8"))
    store = StateStore(args.home / "state.db")
    store.load_plan(plan)
    executor, image = make_executor(args.executor, plan, args.repo.resolve())
    forge = None
    if args.github:
        owner, name = GitHub.parse_remote(git.remote_url(args.repo, "origin"))
        forge = GitHub(owner, name, read_secret(GITHUB_PAT_SERVICE))
    runner = Runner(
        store=store,
        repo=args.repo.resolve(),
        home=args.home.resolve(),
        executor=executor,
        forge=forge,
        max_parallel=args.max_parallel,
        memory_probe=(lambda: vm_available_mb(image)) if image else None,
    )
    runner.run()
    left = [t.task_id for t in store.tasks() if t.status != "done"]
    if left:
        logging.getLogger("baton.runner").info("終わっていないタスク：%s", left)
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
