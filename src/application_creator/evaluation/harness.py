"""評価の実験 1 回（docs/evaluation.md の「実験の流れ」）。

問題 × 設定 × くり返しごとに、実験の置き場（<root>/experiments/<ID>/runs/<問題>/<設定>/r<N>/）に、
手元の裸のリポジトリ（origin.git）と、その clone（repo）と、ランナーの状態（home）を作る。
ランナーはふだんどおり動き、PR・CI・マージは手元の git（adapters.local_forge）で行う。GitHub には触れない。

役が仕事を終えたら（マージ・人の確認待ち・時間切れ）、main を新しく clone し、hidden/ を写して受け入れテストを
動かす。マージまで行った回は、そのあとで LLM の採点役（参考）に、別に clone した main（hidden/ は入れない）を
読ませる。点は gen_ai.evaluation.result（外からの採点）として問題 1 つの根のスパンの中に出し、results.json に残す。

役・CI・受け入れテストは、どれも backend（Executor と Checker の形）に頼む。作り物の回はこのプロセスの中
（evaluation.inline.InlineChecker）、本物の回は DockerExecutor（CI と受け入れテストはネットワークを切った
コンテナ。run_check）。
"""

import json
import logging
import secrets
import shutil
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from pydantic import ValidationError

from application_creator.adapters.local_forge import LocalForge, clone, init_origin
from application_creator.adapters.state import StateStore
from application_creator.adapters.telemetry import save_config
from application_creator.core.evaluation import (
    EVALUATOR_VERSION,
    JUDGE_CRITERIA,
    JUDGE_PREFIX,
    SCORE_NAMES,
    ConfigDiff,
    EvalConfig,
    ExperimentResults,
    JudgeReport,
    Outcome,
    ProblemResult,
    TestCounts,
    apply_diff,
    hidden_counts,
    score,
)
from application_creator.core.feature import PROJECT_FILE, ExecPlan, ProjectInfo, TaskList
from application_creator.core.models import RunRecord, RunSpec
from application_creator.core.plan import Plan, TaskSpec
from application_creator.core.telemetry import NULL_TELEMETRY, EvaluationResult, TelemetrySink, VersionStamp
from application_creator.core.telemetry import config_version as version_of
from application_creator.core.trace import Span, new_span_id, new_trace_id
from application_creator.evaluation import fakes
from application_creator.evaluation.suites import SuiteProblem, load_config, load_problems
from application_creator.roles import (
    JUDGE_VERSION,
    MODEL,
    RESEARCH_MODEL,
    config_snapshot,
    feature_flow,
    feature_tasks,
    improvement_task,
    judge,
    judge_prompt,
)
from application_creator.runner.loop import Runner, with_setup

log = logging.getLogger("application_creator.evaluation")
FEATURE_ID = "F001"
ITEM_ID = "I001"
HIDDEN_DIR = "hidden"


class Backend(Protocol):
    """役を動かし（Executor）、作業ツリーでコマンドを動かす（Checker）もの。"""

    def __call__(self, spec: RunSpec, worktree: Path, run_dir: Path) -> RunRecord: ...

    def check(
        self, run_id: str, command: str, worktree: Path, run_dir: Path, aws: bool = False, writable: bool = False
    ) -> tuple[int, str]: ...


@dataclass(frozen=True)
class Arm:
    """比べる設定 1 つと、その設定のバージョン。"""

    config: EvalConfig
    version: str


def arm(root: Path, config: EvalConfig, fake: bool) -> Arm:
    """差分を当てた設定から設定のバージョンを計算し、元の JSON を root/telemetry/configs/ に残す（約束 1）。"""
    version, text = version_of(apply_diff(config_snapshot(), config.diff, config.fake if fake else None))
    save_config(root, version, text)
    return Arm(config, version)


def apply_to_task(task: TaskSpec, diff: ConfigDiff) -> TaskSpec:
    """設定の差分をタスクに当てる：役のモデル・指示の足し書き・試行と周の上限。"""
    models = {MODEL: diff.models.get("default"), RESEARCH_MODEL: diff.models.get("research")}
    nodes = []
    for node in task.nodes:
        if node.role is None:
            nodes.append(node)
            continue
        role = node.role
        if (model := models.get(role.model or "")) is not None:
            role = role.model_copy(update={"model": model})
        prompt = node.prompt
        if extra := diff.prompt_additions.get(role.name):
            prompt = f"{prompt}\n\n## この設定で足す指示\n\n{extra}"
        nodes.append(node.model_copy(update={"role": role, "prompt": prompt}))
    return task.model_copy(update={"nodes": nodes, **diff.limits.model_dump(exclude_none=True)})


def _project(checkout: Path) -> ProjectInfo | None:
    path = checkout / PROJECT_FILE
    try:
        return ProjectInfo.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError):
        return None


def local_ci(backend: Backend, logs: Path) -> Callable[[str, Path], tuple[int, str]]:
    """手元の CI：そのコミットの project.json の test_command を、backend の検査で動かす（本物の回はコンテナ）。"""

    def ci(sha: str, checkout: Path) -> tuple[int, str]:
        project = _project(checkout)
        if project is None:
            return 1, f"{PROJECT_FILE} が無いか、形が違う。CI で動かすテストのコマンドが分からない"
        command = with_setup(project, project.test_command)
        return backend.check(f"ci-{sha[:12]}", command, checkout, logs / sha[:12])

    return ci


def _plan(item: SuiteProblem, config: Arm, fake: bool) -> tuple[Plan, Callable[..., list[TaskSpec]]]:
    """問題を計画にする。request は機能のグラフ（要求書から）、issue は改善項目（Issue の本文から）。"""
    problem = item.problem
    script = item.folder / "fake" / config.config.fake
    diff = config.config.diff
    if problem.kind == "request":
        task = feature_flow(FEATURE_ID, problem.title, item.prompt)
        if fake:
            task = fakes.with_fakes(task, fakes.request_flow(FEATURE_ID, problem.title, problem.test_command))

        def build(feature_id: str, task_list: TaskList, plan: ExecPlan, project: ProjectInfo) -> list[TaskSpec]:
            specs = feature_tasks(feature_id, task_list, plan, project)
            if fake:
                specs = [fakes.request_task(s, script) for s in specs]
            return [apply_to_task(s, diff) for s in specs]

        return Plan(plan_id=FEATURE_ID, tasks=[apply_to_task(task, diff)]), build
    task = improvement_task(ITEM_ID, problem.title, item.prompt, problem.test_command)
    if fake:
        task = fakes.issue_task(task, script, problem.title)
    return Plan(plan_id=ITEM_ID, tasks=[apply_to_task(task, diff)]), feature_tasks


def _outcome(store: StateStore, timed_out: bool) -> Outcome:
    statuses = [t.status for t in store.tasks()]
    if statuses and all(s == "done" for s in statuses):
        return "merged"
    if timed_out:
        return "timeout"
    if "waiting_human" in statuses:
        return "waiting_human"
    return "stuck"


def accept(item: SuiteProblem, origin: Path, folder: Path, backend: Backend) -> TestCounts:
    """main を新しく clone し、hidden/ を写して受け入れテストを動かす。出力は accept.log に残す。"""
    checkout = folder / "accept"
    if checkout.exists():
        shutil.rmtree(checkout)
    clone(origin, checkout)
    shutil.copytree(item.folder / HIDDEN_DIR, checkout / HIDDEN_DIR, dirs_exist_ok=True)
    code, output = backend.check(
        f"accept-{item.problem.name}-{folder.parent.name}-{folder.name}",
        item.problem.accept_command,
        checkout,
        folder / "accept-run",
        writable=True,
    )
    junit = None
    if item.problem.junit and (checkout / item.problem.junit).is_file():
        junit = (checkout / item.problem.junit).read_text(encoding="utf-8", errors="replace")
    (folder / "accept.log").write_text(f"exit {code}\n{output}", encoding="utf-8")
    return hidden_counts(code, output, junit)


def run_judge(
    item: SuiteProblem, config: Arm, origin: Path, folder: Path, settings: "RunSettings"
) -> JudgeReport | None:
    """LLM の採点役（参考）に、main を読ませて点を付けさせる。hidden/ は見せない（新しく clone した main だけ）。

    答えが形に合わないか、役が失敗したら None（点を出さない）。点は関門にも、ランナーの判断にも使わない。
    """
    checkout = folder / "judge"
    if checkout.exists():
        shutil.rmtree(checkout)
    clone(origin, checkout)
    spec = RunSpec(
        run_id=f"judge-{item.problem.name}-{folder.parent.name}-{folder.name}",
        task_id="judge",
        role=judge(),
        prompt=judge_prompt(item.problem.title, item.prompt),
        node="judge",
        fake_script=fakes.judge_script(config.config.fake) if settings.fake else None,
    )
    try:
        record = settings.backend(spec, checkout, folder / "judge-run")
    except Exception:
        log.exception("%s（%s）の採点役が止まった", item.problem.name, config.config.name)
        return None
    if record.verdict != "passed":
        log.warning("%s（%s）の採点役：%s", item.problem.name, config.config.name, record.verdict)
        return None
    try:
        return JudgeReport.model_validate(record.structured)
    except ValidationError:
        log.warning("%s（%s）の採点役の答えが形に合わない", item.problem.name, config.config.name)
        return None


@dataclass(frozen=True)
class RunSettings:
    fake: bool
    backend: Backend
    telemetry: TelemetrySink
    poll_s: float
    timeout_s: float | None
    max_parallel: int
    memory_probe: Callable[[], float | None] | None


def solve(
    suite: str, item: SuiteProblem, config: Arm, folder: Path, repeat: int, settings: RunSettings
) -> ProblemResult:
    """問題 1 つを、設定 1 つで 1 回解かせて採点する。"""
    problem = item.problem
    started_ns, started = time.time_ns(), time.monotonic()
    folder.mkdir(parents=True, exist_ok=True)
    origin = folder / "origin.git"
    if problem.kind == "issue":
        init_origin(origin, item.folder / "seed", f"chore: {problem.name} の最初のリポジトリ")
    else:
        init_origin(origin, {"README.md": f"# {problem.title}\n"}, f"chore: {problem.name} を始める")
    repo = clone(origin, folder / "repo")
    forge = LocalForge(origin, local_ci(settings.backend, folder / "ci"), workdir=folder / "forge")
    plan, build = _plan(item, config, settings.fake)
    home = folder / "home"
    store = StateStore(home / "state.db")
    store.load_plan(plan)
    product = f"eval:{suite}/{problem.name}"
    runner = Runner(
        store=store,
        repo=repo,
        home=home,
        executor=settings.backend,
        forge=forge,
        max_parallel=settings.max_parallel,
        poll_s=settings.poll_s,
        build_tasks=build,
        take_dependabot=False,
        memory_probe=settings.memory_probe,
        telemetry=settings.telemetry,
        config_version=config.version,
        product=product,
        name=f"eval-{problem.name}",
    )
    limit = problem.timeout_s if settings.timeout_s is None else settings.timeout_s
    timer = threading.Timer(limit, runner.stop.set)
    if limit <= 0:
        runner.stop.set()
    else:
        timer.start()
    try:
        runner.run()
    except Exception:
        log.exception("%s（%s）の途中で止まった", problem.name, config.config.name)
    finally:
        timer.cancel()
    outcome = _outcome(store, runner.stop.is_set())
    hidden = accept(item, origin, folder, settings.backend)
    report = run_judge(item, config, origin, folder, settings) if outcome == "merged" else None
    tasks = store.tasks()
    scores = score(
        outcome,
        hidden,
        attempts=max((store.progress(t.task_id).attempt for t in tasks), default=0),
        cost_usd=sum(r.cost_usd or 0.0 for r in store.runs()),
        duration_s=time.monotonic() - started,
    )
    trace_id = new_trace_id()
    stamp = VersionStamp(product=product, config_version=config.version)
    span = Span(
        trace_id=trace_id,
        span_id=new_span_id(),
        parent_span_id=None,
        name=f"evaluation {problem.name}",
        start_ns=started_ns,
        end_ns=time.time_ns(),
        status="ok" if outcome == "merged" else "error",
    )
    values = scores.model_dump()
    results = [
        EvaluationResult(
            name=name,
            score=float(values[name]),
            label=outcome if name == "merged" else None,
            evaluator_kind="external",
            evaluator_version=EVALUATOR_VERSION,
            stamp=stamp,
        )
        for name in SCORE_NAMES
    ]
    if report is not None:
        results += [
            EvaluationResult(
                name=f"{JUDGE_PREFIX}{criterion}",
                score=float(getattr(report, criterion).score),
                explanation=getattr(report, criterion).reason,
                evaluator_kind="external",
                evaluator_version=JUDGE_VERSION,
                stamp=stamp,
            )
            for criterion in JUDGE_CRITERIA
        ]
    settings.telemetry.span(span, stamp, results)
    log.info("%s（%s）：%s、受け入れ %d/%d", problem.name, config.config.name, outcome, hidden.passed, hidden.total)
    return ProblemResult(
        problem=problem.name,
        kind=problem.kind,
        config=config.config.name,
        config_version=config.version,
        repeat=repeat,
        outcome=outcome,
        hidden=hidden,
        scores=scores,
        trace_id=trace_id,
        folder=folder.relative_to(folder.parents[3]).as_posix(),
        judge=report,
    )


def new_experiment_id() -> str:
    return f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"


def run_experiment(  # noqa: PLR0913 - 実験の選び方と、差し替えられる部品を受け取るため
    *,
    evals: Path,
    suite: str,
    configs: Sequence[str],
    root: Path,
    fake: bool,
    backend: Backend,
    repeat: int = 1,
    problems: Sequence[str] = (),
    telemetry: TelemetrySink = NULL_TELEMETRY,
    poll_s: float = 0.5,
    timeout_s: float | None = None,
    max_parallel: int = 2,
    memory_probe: Callable[[], float | None] | None = None,
    experiment_id: str | None = None,
) -> ExperimentResults:
    """問題のセットの版を、設定ごとに repeat 回ずつ解かせて採点し、<root>/experiments/<ID>/results.json に残す。"""
    if repeat < 1:
        raise ValueError("くり返しの回数は 1 以上")
    items = load_problems(evals, suite)
    if problems:
        if unknown := sorted(set(problems) - {i.problem.name for i in items}):
            raise ValueError(f"{suite} に無い問題：{unknown}")
        items = [i for i in items if i.problem.name in problems]
    root = root.resolve()
    arms = [arm(root, load_config(evals, name), fake) for name in configs]
    experiment_id = experiment_id or new_experiment_id()
    folder = root / "experiments" / experiment_id
    folder.mkdir(parents=True, exist_ok=False)
    started = time.time()
    (folder / "experiment.json").write_text(
        json.dumps(
            {"suite": suite, "configs": list(configs), "repeat": repeat, "fake": fake, "started_at": started},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    settings = RunSettings(fake, backend, telemetry, poll_s, timeout_s, max_parallel, memory_probe)
    results = [
        solve(suite, item, a, folder / "runs" / item.problem.name / a.config.name / f"r{n}", n, settings)
        for n in range(1, repeat + 1)
        for item in items
        for a in arms
    ]
    out = ExperimentResults(
        experiment_id=experiment_id,
        suite=suite,
        fake=fake,
        started_at=started,
        ended_at=time.time(),
        configs={a.config.name: a.version for a in arms},
        results=results,
    )
    (folder / "results.json").write_text(out.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return out
