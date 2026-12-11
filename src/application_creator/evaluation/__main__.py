"""評価の実験を動かす（docs/evaluation.md・docs/operations.md）。

python -m application_creator.evaluation run --suite starter@v1 --config baseline --config sloppy \\
    [--repeat N] [--fake] [--problem 名前 ...] [--baseline 名前] --root <置き場所> [--telemetry]
python -m application_creator.evaluation propose --experiment <ID> [--baseline 名前] --root <置き場所>

--fake は作り物の役で回す（利用枠を使わない）。--fake が無ければ本物の役で回す（Colima とキーチェーンの
Claude の鍵が要る。役は通信を絞るネットワーク、CI と受け入れテストはネットワークを切ったコンテナで動かす）。
結果は <root>/experiments/<ID>/results.json。終わったら、基準の設定（--baseline、既定は baseline）より良い設定を
設定の直しの案として <root>/proposals/ に置く（本番の設定は変えない。採用は人が画面か API で）。
終了コード：終わったら 0、引数か問題のセットが違えば 2。
"""

import argparse
import logging
import sys
from collections.abc import Callable
from pathlib import Path

from application_creator.adapters.containers import vm_available_mb
from application_creator.evaluation.harness import Backend, run_experiment
from application_creator.evaluation.inline import InlineChecker
from application_creator.evaluation.proposals import Considered, propose
from application_creator.evaluation.suites import DEFAULT_EVALS, SuiteError
from application_creator.runner.__main__ import LOG_FORMAT, make_executor, start_collector, start_telemetry
from application_creator.runner.executors import DockerExecutor

log = logging.getLogger("application_creator.evaluation")


def real_backend(root: Path) -> tuple[Backend, Callable[[], float | None] | None]:
    """本物の役の backend：常駐と同じ DockerExecutor（プロダクトのイメージは作業ツリーから作る）。"""
    executor, image = make_executor("docker", None, root, feature=True)
    if not isinstance(executor, DockerExecutor):
        raise RuntimeError("本物の回は DockerExecutor で動かす")
    return executor, (lambda: vm_available_mb(image)) if image else None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m application_creator.evaluation")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="問題のセットを、設定ごとに解かせて採点する")
    run.add_argument("--suite", required=True, help="<名前>@v<版>（台帳にある版だけ）")
    run.add_argument("--config", action="append", required=True, help="evals/configs/<名前>.json の名前。何度も書ける")
    run.add_argument("--repeat", type=int, default=1, help="問題と設定の組ごとのくり返しの回数")
    run.add_argument("--problem", action="append", default=[], help="この問題だけを解かせる。何度も書ける")
    run.add_argument("--fake", action="store_true", help="作り物の役で回す（利用枠を使わない）")
    run.add_argument("--root", type=Path, required=True, help="置き場所。実験は <root>/experiments/<ID>/")
    run.add_argument("--evals", type=Path, default=DEFAULT_EVALS, help="問題のセットと設定の置き場（evals/）")
    run.add_argument("--telemetry", action="store_true", help="観測の Collector を起こし、記録を OTLP で送る")
    run.add_argument("--max-parallel", type=int, default=2)
    run.add_argument("--poll-s", type=float, default=0.5, help="CI を見に行く間隔（秒）")
    run.add_argument("--timeout-s", type=float, help="問題ごとの時間の上限を、この秒数にする")
    run.add_argument("--baseline", default="baseline", help="案を出すときの基準の設定（今の本番と同じ差分のもの）")
    prop = sub.add_parser("propose", help="終わった実験の結果から、設定の直しの案を出し直す")
    prop.add_argument("--experiment", required=True, help="実験の ID（<root>/experiments/<ID>/）")
    prop.add_argument("--baseline", default="baseline", help="基準の設定（今の本番と同じ差分のもの）")
    prop.add_argument("--root", type=Path, required=True, help="置き場所")
    prop.add_argument("--evals", type=Path, default=DEFAULT_EVALS, help="設定の置き場（evals/）")
    return parser


def _print_considered(considered: list[Considered]) -> None:
    for c in considered:
        if c.proposal is not None:
            improved = ", ".join(c.proposal.evidence.improved)
            print(f"案\t{c.candidate}\t{c.proposal.id}\t良くなった点 {improved}")
        else:
            print(f"案にしない\t{c.candidate}\t{'／'.join(c.judgement.reasons)}")


def main(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    root: Path = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    if args.command == "propose":
        try:
            _print_considered(
                propose(root=root, evals=args.evals, experiment_id=args.experiment, baseline=args.baseline)
            )
        except SuiteError as exc:
            print(exc, file=sys.stderr)
            return 2
        return 0
    if not logging.getLogger().handlers:
        logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    if args.telemetry:
        start_collector(root)
    telemetry, _ = start_telemetry(root)
    backend: Backend
    probe = None
    if args.fake:
        backend = InlineChecker()
    else:
        backend, probe = real_backend(root)
    try:
        results = run_experiment(
            evals=args.evals,
            suite=args.suite,
            configs=args.config,
            root=root,
            fake=args.fake,
            backend=backend,
            repeat=args.repeat,
            problems=args.problem,
            telemetry=telemetry,
            poll_s=args.poll_s,
            timeout_s=args.timeout_s,
            max_parallel=args.max_parallel,
            memory_probe=probe,
        )
    except (SuiteError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2
    for r in results.results:
        print(
            f"{r.problem}\t{r.config}\t{r.outcome}\t受け入れ {r.hidden.passed}/{r.hidden.total}\t"
            f"関門の甘さ {r.scores.gate_leak}"
        )
    print(root / "experiments" / results.experiment_id / "results.json")
    if args.baseline in results.configs:
        _print_considered(
            propose(root=root, evals=args.evals, experiment_id=results.experiment_id, baseline=args.baseline)
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
