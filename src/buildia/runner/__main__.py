"""ランナーを動かす。

- python -m buildia.runner run --plan plan.json --repo <プロダクトのリポジトリ> --home <状態の置き場所>
- python -m buildia.runner feature --request 要求書.md --id F001 --title 名前 --repo <プロダクト>
  [--new] --github
  要求書 1 つから、機能のグラフ（要件定義 → … → 計画）と、展開したタスクを最後まで動かす。
  --new は、GitHub にリポジトリを作り、--repo のフォルダ（まだ無いもの）に置く
- python -m buildia.runner fleet --root <Buildia の置き場所> --github
  登録したプロダクト（<root>/products/）をまとめて常駐で動かす（M8）。新しいプロダクトの依頼も受け取る
- python -m buildia.runner daemon --repo <プロダクト> --home <状態の置き場所> --github
  常駐して、home/inbox/*.json の計画を拾って動かす（#21）。起こし方を home/runner.json に残し、
  サーバーは生きている印が古くなったら、それで起こし直す。home ごとに 1 つだけ動く

記録はすべて home の下に残す（state.db、runs/、runner.log）。画面にも同じものを出す。
終了コード：すべてのタスクが終わったら 0、終わらないタスクが残ったら 1。
"""

import argparse
import atexit
import importlib
import json
import logging
import os
import shutil
import signal
import sys
import threading
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path

from buildia.adapters import analysis, collector, egress, git, products, proposals
from buildia.adapters.cloud_sessions import routine_from_keychain
from buildia.adapters.containers import DiskReading, disk_problem, vm_available_mb, vm_free_disk_mb
from buildia.adapters.delivery import DockerDelivery
from buildia.adapters.github import GitHub, git_auth_env
from buildia.adapters.images import (
    build_product_image,
    ensure_agent_image,
    prune_buildia_images,
)
from buildia.adapters.keychain import CLAUDE_TOKEN_SERVICE, GITHUB_PAT_SERVICE, read_secret
from buildia.adapters.state import StateStore
from buildia.adapters.telemetry import OtelTelemetry, from_env, save_config, service_commit_time
from buildia.core.cloud_budget import FireBudget
from buildia.core.config_diff import ConfigDiff, apply_diff
from buildia.core.egress import ALLOW_ENV, parse_allow
from buildia.core.liveness import HEARTBEAT_S
from buildia.core.plan import Plan, TaskSpec
from buildia.core.products import ProductInfo, ProductRequest
from buildia.core.profiles import egress_hosts
from buildia.core.telemetry import TelemetrySink, agent_env, config_version
from buildia.roles import config_snapshot, feature_flow
from buildia.runner.cloud import CloudSessionExecutor
from buildia.runner.daemon import Heartbeat, acquire_lock
from buildia.runner.executors import Checker, DockerExecutor, Executor
from buildia.runner.fleet import Fleet
from buildia.runner.loop import Runner
from buildia.runner.product import init_product_repo

DEFAULT_HOME = Path.home() / "Library" / "Application Support" / "baton"
LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"
# クラウドのセッションを起こした時刻（1 時間の回数の柵）。予定タスクの上限はアカウントごとなので、Mac に 1 つ
CLOUD_FIRES = Path.home() / ".buildia" / "cloud-fires.json"


def feature_plan(request: Path, feature_id: str, title: str) -> Plan:
    text = request.read_text(encoding="utf-8")
    return Plan(plan_id=feature_id, tasks=[feature_flow(feature_id, title, text, profiles=True)])


def feature_starter(info: ProductInfo) -> Callable[[str, str, str], TaskSpec]:
    """そのプロダクトの機能のグラフ。取り込んだものは、土台役に Dependabot の設定を足させない（11.3 節）。

    新しいプロダクトは型（プロファイル）を選ぶ（11.9 節）。取り込んだものは選ばない（feature_flow が外す）。
    """
    return partial(feature_flow, adopted=info.adopted, profiles=True)


def production_config(root: Path) -> tuple[str, ConfigDiff | None]:
    """本番の設定のバージョンと、人が採用した差分（<root>/config/active.json。docs/evaluation.md）。

    差分が無ければコードの設定のまま。設定のバージョンは差分を当てたものから計算し、その元の JSON を
    root/telemetry/configs/ に残す。どの差分を当てたかを記録に書く。ここは読むだけで、active.json は書かない。
    """
    active = proposals.active(root)
    diff = active.diff if active else None
    version, text = config_version(apply_diff(config_snapshot(), diff or ConfigDiff()))
    save_config(root, version, text)
    log = logging.getLogger("buildia.runner")
    if active is None:
        log.info("本番の設定：差分なし（コードの設定のまま）。設定のバージョン %s", version)
    else:
        log.info(
            "本番の設定：差分 %s（採用した案 %s）を当てる。設定のバージョン %s",
            active.name,
            active.proposal_id,
            version,
        )
    return version, diff


def start_runtime(root: Path) -> tuple[TelemetrySink, str, ConfigDiff | None]:
    """観測の口と、本番の設定（バージョンと差分）。"""
    version, diff = production_config(root)
    sink = from_env(os.environ, service_name="buildia-runner")
    if isinstance(sink, OtelTelemetry):
        logging.getLogger("buildia").addHandler(sink.log_handler())
        atexit.register(sink.shutdown)
    return sink, version, diff


def start_telemetry(root: Path) -> tuple[TelemetrySink, str]:
    """観測の口と設定のバージョン（docs/observability.md）。送り先は OTEL_EXPORTER_OTLP_ENDPOINT。

    設定のバージョンの元の JSON は root/telemetry/configs/ に版ごとに一度だけ残す。送り先があれば、
    ログも OTLP で送り、終わるときに残りを送ってから閉じる。人が採用した本番の設定の差分があれば当てる。
    """
    sink, version, _ = start_runtime(root)
    return sink, version


AGENT_OTLP = "BUILDIA_AGENT_OTLP"  # 役のコンテナの送り先。start_collector が置く


def start_collector(root: Path) -> str:
    """Collector を起こし（動いていればそのまま）、ランナーと役のコンテナの送り先にする（--telemetry）。"""
    endpoint = collector.ensure(root)
    collector.wait_ready(endpoint)
    os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = endpoint
    os.environ[AGENT_OTLP] = collector.AGENT_ENDPOINT
    logging.getLogger("buildia.runner").info("観測の Collector に送る（%s）", endpoint)
    return endpoint


def _maybe_collector(args: argparse.Namespace, root: Path) -> None:
    """--telemetry なら Collector を起こす。起こせなくても仕事は止めない（記録を送らずに動く）。"""
    if not args.telemetry:
        return
    try:
        start_collector(root)
    except Exception:
        logging.getLogger("buildia.runner").exception("観測の Collector を起こせなかった。記録を送らずに動く")


def _agent_telemetry() -> dict[str, str] | None:
    """役のコンテナに渡す観測の設定。Collector が無ければ渡さない。"""
    endpoint = os.environ.get(AGENT_OTLP)
    return agent_env(endpoint) if endpoint else None


def start_egress(image: str) -> str:
    """通信を絞るプロキシを起こし（動いていればそのまま）、本物の役が入るネットワークを返す（#145）。

    足す名前は BUILDIA_EGRESS_ALLOW（カンマ区切り）と、型（プロファイル）が要る通信先。起こせなければ
    例外にする（本物の役を、通信を絞らずに動かさない）。Collector より後に呼ぶ（動いている Collector を
    内側のネットワークにつなぐため）。
    """
    extra = parse_allow(os.environ.get(ALLOW_ENV))
    extra += tuple(h for h in egress_hosts() if h not in extra)  # 型が要る通信先（#240）
    network = egress.ensure(image, extra_hosts=extra)
    logging.getLogger("buildia.runner").info("本物の役は通信を絞るネットワーク（%s）で動かす", network)
    return network


class DiskSpaceError(RuntimeError):
    pass


def _host_free_mb() -> float:
    return shutil.disk_usage(Path.home()).free / 1024 / 1024


def _check_disk(image: str | None) -> None:
    problem = disk_problem(_host_free_mb(), vm_free_disk_mb(image) if image else None)
    if problem:
        raise DiskSpaceError(problem)


def make_executor(name: str, plan: Plan | None, repo: Path, feature: bool = False) -> tuple[Executor, str | None]:
    """ノードを動かす道具と、使うイメージ。イメージはコードの版に合わせ、プロダクトの道具を足す。

    機能（feature）と常駐（plan が None）では、プロダクトの道具は土台役が途中で足し、AWS を使うタスクもあとで分かる。
    そこで Agent SDK と AWS Emulator を入れておき、プロダクトのイメージは実行ごとに作業ツリーの .baton/Dockerfile
    から作る（中身が同じなら作り直さない）。
    """
    if name == "docker":
        _check_disk(None)  # イメージを作る前に、Mac のディスクを確かめる
        if plan is None:
            feature = True
        tasks = plan.tasks if plan else []
        real = plan is None or any(n.kind == "agent" and n.fake_script is None for t in tasks for n in t.nodes)
        aws = feature or any(task.aws for task in tasks)
        base = ensure_agent_image(install_sdk=real, install_emulator=aws)
        # 古いイメージを消す前に、プロキシを今のイメージで起こし直す（古いプロキシがイメージをつかんだままにしない）
        network = start_egress(base) if real else None
        removed = prune_buildia_images(keep={base})  # 動き出すときは、ほかに使っているものは無い
        if removed:
            logging.getLogger("buildia.runner").info("古いイメージを消した：%s", ", ".join(removed))
        _check_disk(base)
        token = read_secret(CLAUDE_TOKEN_SERVICE) if real else None
        if feature:
            docker_executor = DockerExecutor(
                base, token, image_for=build_product_image, telemetry_env=_agent_telemetry(), egress_network=network
            )
            return docker_executor, base
        image = build_product_image(repo, base=base)
        return DockerExecutor(image, token, telemetry_env=_agent_telemetry(), egress_network=network), image
    if name == "cloud":
        # 役はクラウドのセッションで動かす（M19、基本設計書 9.5）。テストのゲートは今までどおり Mac の Docker で動かす
        checker, gate_image = make_executor("docker", plan, repo, feature=feature)
        if not isinstance(checker, Checker):
            raise TypeError("docker の道具にゲートが無い")
        return CloudSessionExecutor(
            routine_from_keychain(),
            checker,
            budget=FireBudget(path=CLOUD_FIRES),
            git_env=git_auth_env(read_secret(GITHUB_PAT_SERVICE)),
        ), gate_image
    module, _, attr = name.partition(":")
    factory = getattr(importlib.import_module(module), attr)
    executor: Executor = factory()
    return executor, None


class _ProductLog(logging.Filter):
    """そのプロダクトのスレッド（ランナーと、その実行のスレッド）の記録だけを通す。"""

    def __init__(self, name: str) -> None:
        super().__init__()
        self.prefix = f"p:{name}"

    def filter(self, record: logging.LogRecord) -> bool:
        return (record.threadName or "").startswith(self.prefix)


class _ProductRunner:
    """プロダクト 1 つのランナー。動いている間、そのプロダクトの状態に生きている印を書く。"""

    def __init__(self, runner: Runner, heartbeat_s: float) -> None:
        self.runner = runner
        self.stop = runner.stop
        self.heartbeat_s = heartbeat_s

    def run(self, forever: bool = False) -> None:
        last = self.runner.store.heartbeat()  # 印を書き始める前に、前の最後の印を読む（戻るまでの時間の SLO）
        self.runner.last_seen = last[0] if last else None
        with Heartbeat(self.runner.store, self.heartbeat_s):
            self.runner.run(forever=forever)


def build_fleet(
    root: Path,
    executor: str,
    github: bool,
    max_parallel: int,
    signal_poll_s: float,
    heartbeat_s: float = HEARTBEAT_S,
    deliver: bool = False,
) -> Fleet:
    """複数のプロダクトをまとめて動かす（M8、基本設計書 8.3 節）。コンテナを動かす道具とイメージは全部で 1 つ。"""
    root = root.resolve()
    run_executor, image = make_executor(executor, None, root, feature=True)
    pat = read_secret(GITHUB_PAT_SERVICE) if github else None
    handlers: dict[str, logging.Handler] = {}
    telemetry, config, diff = start_runtime(root)
    deliverer = DockerDelivery(root) if deliver else None  # 配達先は全部のプロダクトで 1 つ（Caddy も 1 つ）

    def make_runner(info: ProductInfo, slots: threading.BoundedSemaphore) -> _ProductRunner:
        home = products.home_of(root, info.name).resolve()  # 取り込んだプロダクトは、元の場所へのリンク
        repo = products.repo_of(root, info.name).resolve()
        home.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(home / "runner.log", encoding="utf-8")
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        handler.addFilter(_ProductLog(info.name))
        if old := handlers.pop(info.name, None):  # 落ちて起こし直すとき、記録の出口を重ねない
            logging.getLogger().removeHandler(old)
            old.close()
        handlers[info.name] = handler
        logging.getLogger().addHandler(handler)
        if logging.getLogger("buildia").getEffectiveLevel() > logging.INFO:
            logging.getLogger("buildia").setLevel(logging.INFO)  # プロダクトの記録には、進み具合（INFO）を残す
        forge = None
        if pat is not None:
            owner, name = GitHub.parse_remote(git.remote_url(repo, "origin"))
            forge = GitHub(owner, name, pat)
        runner = Runner(
            store=StateStore(home / "state.db"),
            repo=repo,
            home=home,
            executor=run_executor,
            forge=forge,
            max_parallel=max_parallel,
            base=info.base,
            memory_probe=(lambda: vm_available_mb(image)) if image else None,
            signal_poll_s=signal_poll_s,
            slots=slots,
            name=f"p:{info.name}",
            daily_limit=info.daily_limit,
            take_dependabot=info.dependabot,
            reload_settings=lambda: products.find(root, info.name),
            start_feature=feature_starter(info),
            on_repo_gone=lambda reason: products.pause(
                root, info.name, f"GitHub のリポジトリが見つからない：{reason}", time.time()
            ),
            disk_probe=lambda: DiskReading(_host_free_mb(), vm_free_disk_mb(image) if image else None),
            telemetry=telemetry,
            config_version=config,
            config_diff=diff,
            product=info.name,
            deliverer=deliverer,
        )
        return _ProductRunner(runner, heartbeat_s)

    def create_repo(request: ProductRequest, repo: Path) -> str:
        if pat is None:
            raise RuntimeError("新しいプロダクトのリポジトリを作るには --github が要る")
        owner = GitHub("-", "-", pat).login()
        init_product_repo(GitHub(owner, request.name, pat), repo, request.title, name=request.name)
        return f"https://github.com/{owner}/{request.name}"

    def adopt_repo(request: ProductRequest, repo: Path) -> tuple[str, str]:
        if pat is None or request.adopt is None:
            raise RuntimeError("既存のリポジトリを取り込むには --github が要る")
        owner, name = request.adopt.split("/")
        gh = GitHub(owner, name, pat)
        base = gh.default_branch()  # PAT で読めなければ、ここで落ちる（理由を書いて bad/ に移す）
        gh.clone(repo)
        return f"https://github.com/{owner}/{name}", base

    return Fleet(
        root,
        make_runner=make_runner,
        create_repo=create_repo,
        adopt_repo=adopt_repo,
        max_parallel=max_parallel,
        telemetry=telemetry,
        commit_time=service_commit_time(),
        slo_check=partial(check_slo, root),
    )


def check_slo(root: Path) -> list[dict[str, object]]:
    """SLO を計算して <root>/runs/slo.json に書き、知らせが鳴り始めたか止んだら runs/alerts.jsonl に足す。"""
    now = time.time()
    merges = analysis.main_merges(Path(__file__).resolve().parent, now=now)
    added = analysis.check(root / "telemetry", root / "runs", now=now, merges=merges)
    for row in added:
        logging.getLogger("buildia.runner").warning("SLO の知らせ：%s（%s）", row["title"], row["state"])
    return added


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m buildia.runner")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="計画を最後まで（または止まるところまで）動かす")
    run.add_argument("--plan", type=Path, required=True)
    run.add_argument("--repo", type=Path, required=True)
    run.add_argument("--home", type=Path, default=DEFAULT_HOME)
    run.add_argument("--executor", default="docker", help="docker・cloud か、テスト用の module:attr")
    run.add_argument("--telemetry", action="store_true", help="観測の Collector を起こし、記録を OTLP で送る")
    run.add_argument("--max-parallel", type=int, default=2)
    run.add_argument("--github", action="store_true", help="PR・CI・マージを本物の GitHub で行う（PAT はキーチェーン）")
    feat = sub.add_parser("feature", help="要求書 1 つから、機能を最後まで（または止まるところまで）動かす")
    feat.add_argument("--request", type=Path, required=True, help="人が書いた要求書（md）")
    feat.add_argument("--id", required=True, help="機能の ID（例：F001）")
    feat.add_argument("--title", required=True)
    feat.add_argument("--repo", type=Path, required=True)
    feat.add_argument("--new", action="store_true", help="GitHub にリポジトリを作る（名前は --repo のフォルダの名前）")
    feat.add_argument("--home", type=Path, help="状態の置き場所。無ければ <既定の場所>/products/<--repo の名前>")
    feat.add_argument("--executor", default="docker", help="docker・cloud か、テスト用の module:attr")
    feat.add_argument("--telemetry", action="store_true", help="観測の Collector を起こし、記録を OTLP で送る")
    feat.add_argument("--max-parallel", type=int, default=2)
    feat.add_argument("--github", action="store_true", help="PR・CI・マージを本物の GitHub で行う（機能では必須）")
    feat.add_argument(
        "--deliver",
        type=Path,
        metavar="ROOT",
        help="マージしたら手元の配達先（Docker と Caddy）に置く。ROOT は配達の台帳の置き場所（常駐と同じにする。M23）",
    )
    dmn = sub.add_parser("daemon", help="常駐して、home/inbox の計画を拾って動かす")
    dmn.add_argument("--repo", type=Path, required=True)
    dmn.add_argument("--home", type=Path, default=DEFAULT_HOME)
    dmn.add_argument("--executor", default="docker", help="docker・cloud か、テスト用の module:attr")
    dmn.add_argument("--telemetry", action="store_true", help="観測の Collector を起こし、記録を OTLP で送る")
    dmn.add_argument("--max-parallel", type=int, default=2)
    dmn.add_argument("--github", action="store_true", help="PR・CI・マージを本物の GitHub で行う（PAT はキーチェーン）")
    dmn.add_argument("--heartbeat-s", type=float, default=HEARTBEAT_S, help="生きている印を書く間隔（秒）")
    dmn.add_argument(
        "--signal-poll-s", type=float, default=300.0, help="入口の Issue と Dependabot の PR を見る間隔（秒）"
    )
    flt = sub.add_parser("fleet", help="登録したプロダクトをまとめて常駐で動かす（M8）")
    flt.add_argument("--root", type=Path, default=DEFAULT_HOME, help="Buildia の置き場所（products/ と inbox/）")
    flt.add_argument("--executor", default="docker", help="docker・cloud か、テスト用の module:attr")
    flt.add_argument("--telemetry", action="store_true", help="観測の Collector を起こし、記録を OTLP で送る")
    flt.add_argument("--max-parallel", type=int, default=2, help="同時に動かすコンテナの数（全部のプロダクトで）")
    flt.add_argument("--github", action="store_true", help="PR・CI・マージとリポジトリの作成を本物の GitHub で行う")
    flt.add_argument("--deliver", action="store_true", help="マージしたら手元の配達先（Docker と Caddy）に置く（M23）")
    flt.add_argument(
        "--signal-poll-s", type=float, default=300.0, help="入口の Issue と Dependabot の PR を見る間隔（秒）"
    )
    slo = sub.add_parser("slo", help="観測の記録から SLO を計算し、知らせを書く（docs/slo.md）")
    slo.add_argument("--root", type=Path, default=DEFAULT_HOME, help="Buildia の置き場所")
    return parser


def _run_slo(root: Path) -> int:
    added = check_slo(root)
    print((root / "runs" / "slo.json").read_text(encoding="utf-8"), end="")
    for row in added:
        print(json.dumps(row, ensure_ascii=False))
    return 0


def _run_fleet(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format=LOG_FORMAT,
        handlers=[logging.FileHandler(root / "fleet.log", encoding="utf-8"), logging.StreamHandler()],
    )
    lock = acquire_lock(root)
    if lock is None:
        logging.getLogger("buildia.runner").info("この root では、もう fleet が動いている。何もしないで終わる")
        return 0
    _maybe_collector(args, root)
    with lock:
        fleet = build_fleet(
            root, args.executor, args.github, args.max_parallel, args.signal_poll_s, deliver=args.deliver
        )
        # launchd などが止めるとき（SIGTERM）は、決まった止め方にする（SLO で止まっていた時間に数えない）
        signal.signal(signal.SIGTERM, lambda *_: fleet.stop.set())
        fleet.run()
    return 0


def main(argv: list[str]) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command in ("fleet", "slo"):  # 置き場所（root）ごとに動くもの
        return _run_fleet(args) if args.command == "fleet" else _run_slo(args.root.resolve())
    if args.command == "feature":
        if not args.github:
            parser.error("feature には --github が要る（PR・CI・マージを GitHub で行うため）")
        # 機能とタスクの ID（F001 など）はプロダクトごとなので、状態もプロダクトごとに分ける
        args.home = args.home or DEFAULT_HOME / "products" / args.repo.name

    args.home.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format=LOG_FORMAT,
        handlers=[logging.FileHandler(args.home / "runner.log", encoding="utf-8"), logging.StreamHandler()],
    )
    lock = None
    if args.command == "daemon":
        lock = acquire_lock(args.home)
        if lock is None:
            logging.getLogger("buildia.runner").info("この home では、もうランナーが動いている。何もしないで終わる")
            return 0
        # サーバーが同じ形で起こし直せるように、起こし方を残す
        (args.home / "runner.json").write_text(
            json.dumps({"argv": argv, "cwd": str(Path.cwd())}, ensure_ascii=False), encoding="utf-8"
        )
    _maybe_collector(args, args.home)
    feature = args.command == "feature"
    plan: Plan | None = None
    if feature:
        plan = feature_plan(args.request, args.id, args.title)
        if args.new:
            pat = read_secret(GITHUB_PAT_SERVICE)
            owner = GitHub("-", "-", pat).login()
            init_product_repo(GitHub(owner, args.repo.name, pat), args.repo, args.title)
    elif args.command == "run":
        plan = Plan.model_validate_json(args.plan.read_text(encoding="utf-8"))
    store = StateStore(args.home / "state.db")
    if plan is not None:
        store.load_plan(plan)
    telemetry, config, diff = start_runtime(args.home)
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
        signal_poll_s=getattr(args, "signal_poll_s", 300.0),
        telemetry=telemetry,
        config_version=config,
        config_diff=diff,
        product=args.repo.resolve().name,
        deliverer=DockerDelivery(args.deliver.resolve()) if getattr(args, "deliver", None) else None,
    )
    if args.command == "daemon":
        last = store.heartbeat()
        runner.last_seen = last[0] if last else None
        with Heartbeat(store, args.heartbeat_s):
            runner.run(forever=True)
        return 0
    runner.run()
    left = [t.task_id for t in store.tasks() if t.status != "done"]
    if left:
        logging.getLogger("buildia.runner").info("終わっていないタスク：%s", left)
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
