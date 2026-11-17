"""ランナーを動かす。

- python -m baton.runner run --plan plan.json --repo <プロダクトのリポジトリ> --home <状態の置き場所>
- python -m baton.runner feature --request 要求書.md --id F001 --title 名前 --repo <プロダクト> [--new] --github
  要求書 1 つから、機能のグラフ（要件定義 → … → 計画）と、展開したタスクを最後まで動かす。
  --new は、GitHub にリポジトリを作り、--repo のフォルダ（まだ無いもの）に置く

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
from baton.roles import feature_flow
from baton.runner.executors import DockerExecutor, Executor
from baton.runner.loop import Runner
from baton.runner.product import init_product_repo

DEFAULT_HOME = Path.home() / "Library" / "Application Support" / "baton"


def feature_plan(request: Path, feature_id: str, title: str) -> Plan:
    return Plan(plan_id=feature_id, tasks=[feature_flow(feature_id, title, request.read_text(encoding="utf-8"))])


def make_executor(name: str, plan: Plan, repo: Path, feature: bool = False) -> tuple[Executor, str | None]:
    """ノードを動かす道具と、使うイメージ。イメージはコードの版に合わせ、プロダクトの道具を足す。

    機能（feature）では、プロダクトの道具は土台役が途中で足し、AWS を使うタスクもあとで分かる。そこで AWS Emulator を
    入れておき、プロダクトのイメージは実行ごとに作業ツリーの .baton/Dockerfile から作る（中身が同じなら作り直さない）。
    """
    if name == "docker":
        real = any(node.kind == "agent" and node.fake_script is None for task in plan.tasks for node in task.nodes)
        aws = feature or any(task.aws for task in plan.tasks)
        base = ensure_agent_image(install_sdk=real, install_emulator=aws)
        token = read_secret(CLAUDE_TOKEN_SERVICE) if real else None
        if feature:
            return DockerExecutor(base, token, image_for=build_product_image), base
        image = build_product_image(repo, base=base)
        return DockerExecutor(image, token), image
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
    feat = sub.add_parser("feature", help="要求書 1 つから、機能を最後まで（または止まるところまで）動かす")
    feat.add_argument("--request", type=Path, required=True, help="人が書いた要求書（md）")
    feat.add_argument("--id", required=True, help="機能の ID（例：F001）")
    feat.add_argument("--title", required=True)
    feat.add_argument("--repo", type=Path, required=True)
    feat.add_argument("--new", action="store_true", help="GitHub にリポジトリを作る（名前は --repo のフォルダの名前）")
    feat.add_argument("--home", type=Path, help="状態の置き場所。無ければ <既定の場所>/products/<--repo の名前>")
    feat.add_argument("--executor", default="docker", help="docker か、テスト用の module:attr")
    feat.add_argument("--max-parallel", type=int, default=2)
    feat.add_argument("--github", action="store_true", help="PR・CI・マージを本物の GitHub で行う（機能では必須）")
    args = parser.parse_args(argv)
    if args.command == "feature":
        if not args.github:
            parser.error("feature には --github が要る（PR・CI・マージを GitHub で行うため）")
        # 機能とタスクの ID（F001 など）はプロダクトごとなので、状態もプロダクトごとに分ける
        args.home = args.home or DEFAULT_HOME / "products" / args.repo.name

    args.home.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(args.home / "runner.log", encoding="utf-8"), logging.StreamHandler()],
    )
    feature = args.command == "feature"
    if feature:
        plan = feature_plan(args.request, args.id, args.title)
        if args.new:
            pat = read_secret(GITHUB_PAT_SERVICE)
            owner = GitHub("-", "-", pat).login()
            init_product_repo(GitHub(owner, args.repo.name, pat), args.repo, args.title)
    else:
        plan = Plan.model_validate_json(args.plan.read_text(encoding="utf-8"))
    store = StateStore(args.home / "state.db")
    store.load_plan(plan)
    executor, image = make_executor(args.executor, plan, args.repo.resolve(), feature=feature)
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
