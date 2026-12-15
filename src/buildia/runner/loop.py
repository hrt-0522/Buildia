"""ランナーのループ：計画のタスクを、依存の順に動かす。推論はしない（基本設計書 2・5・8 節）。

- コンテナを使うノード（agent・tests_must_fail）は、同時に max_parallel 個まで。数えるのはコンテナ
- コンテナを使わないノード（pull_request・ci・merge）は、ランナーがその場で行う。CI は時間をおいて見に行く
- 状態はノードの切れ目ごとに SQLite に書く。落ちても、起こし直せば続きから動く
- 中断した実行は途中から再開しない。残ったコンテナを消し、作業ツリーを最後のコミットに戻し、そのノードを最初から
- 利用枠の上限の返事が来たら、新しいコンテナを起こすのを止め、戻る時刻まで待つ（CI を見に行くのは続ける）
- 失敗したら、決まった規則（core.flow）で、やり直す・戻る・新しい試行・人の確認待ちを決める
"""

import contextlib
import functools
import logging
import shutil
import subprocess
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import partial
from pathlib import Path
from string import Template
from typing import Any

from opentelemetry import context as otel_context
from opentelemetry import trace as otel_trace
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags
from pydantic import ValidationError

from buildia.adapters import docsite, git, interviews
from buildia.adapters.containers import DiskReading
from buildia.adapters.power import keep_awake
from buildia.adapters.state import StateStore
from buildia.core.config_diff import ConfigDiff
from buildia.core.delivery import Deliverer, DeliveryError
from buildia.core.errors import MergeRefusedError, RepoGoneError
from buildia.core.feature import (
    PROJECT_FILE,
    ExecPlan,
    Findings,
    ImplementationReport,
    ProjectInfo,
    TaskList,
    check_exec_plan,
    needs_docs_note,
)
from buildia.core.fingerprint import fingerprint
from buildia.core.flow import Decision, Progress, on_blame, on_failure, on_review, on_success
from buildia.core.improvement import ImprovementItem, item_markdown, run_id_of
from buildia.core.interview import MAX_RESEARCH_PER_MESSAGE, InboxItem, ListenerTurn, ResearchNotes
from buildia.core.models import RoleSpec, RunRecord, RunSpec
from buildia.core.plan import NodeSpec, Plan, TaskSpec
from buildia.core.products import ProductInfo
from buildia.core.profiles import PROFILES_DIR, ProfileChoice, ProfileError, load_profile, materialize
from buildia.core.schedule import backoff_s, ready
from buildia.core.scope import out_of_scope
from buildia.core.telemetry import (
    ATTEMPT,
    CLOUD_SESSION_URL,
    EXECUTOR,
    INTAKE_DURATION,
    INTAKE_TRIAGED,
    ISSUE_NUMBER,
    MERGE_CI_GREEN,
    NULL_TELEMETRY,
    RECOVERY_DURATION,
    RUNNER_RECOVERED,
    TASK_MERGED,
    Attributes,
    EvaluationResult,
    TelemetrySink,
    VersionStamp,
    format_traceparent,
)
from buildia.core.trace import Span, SpanLink, new_span_id, new_trace_id
from buildia.core.validators import validate
from buildia.roles import (
    apply_config,
    dependency_task,
    feature_flow,
    feature_tasks,
    improvement_folder,
    improvement_task,
    interview_task,
)
from buildia.runner.daemon import take_inbox
from buildia.runner.executors import Checker, Cleanable, Executor
from buildia.runner.forge import Forge
from buildia.runner.improve import DependencyBuilder, ImprovementBuilder, dependabot, intake

log = logging.getLogger("buildia.runner")
GATE_VERSION = "1"  # 関門の判定のしかたの版（約束 3 の app_creator.evaluator.version）。判定を変えたら上げる
Verdict3 = tuple[str, str, str | None]  # 評価の記録：(関門の名前, pass / fail / human, 説明)


@contextlib.contextmanager
def _inside(trace_id: str, span_id: str) -> Iterator[None]:
    """そのスパンの中にいることにする。ログにトレースの ID が付く（OpenTelemetry の API だけを使う）。"""
    parent = SpanContext(int(trace_id, 16), int(span_id, 16), is_remote=False, trace_flags=TraceFlags(1))
    token = otel_context.attach(otel_trace.set_span_in_context(NonRecordingSpan(parent)))
    try:
        yield
    finally:
        otel_context.detach(token)


SLOT_WAIT_S = 1.0
DAY_S = 24 * 60 * 60
COUNTED_VERDICTS = (
    "new",
    "dependency_merged",
    "dependency_failed",
    "feature",
    "feature_done",
)  # 1 日の上限で数える、自動で始めたもの
SLOT_KINDS = ("agent", "review", "tests_must_fail", "plan", "interview", "research", "file")
TaskBuilder = Callable[[str, TaskList, ExecPlan, ProjectInfo], list[TaskSpec]]
FEEDBACK_LIMIT = 20_000
CI_MISSING = (
    "CI が始まらなかった。このコミットで動いたワークフローが 1 つも無い。"
    "`.github/workflows/` のワークフローが、push と pull_request のどちらでも動くかを確かめる。"
)


@dataclass(frozen=True)
class Launched:
    task_id: str
    run_id: str
    spec: RunSpec
    node: NodeSpec
    worktree: Path
    started_ns: int
    gate_tree: Path | None = None  # 結合タスクのゲート：この機能の実装が無い状態にテストを重ねた、一時の作業ツリー
    span_id: str = field(default_factory=new_span_id)  # 実行のスパン。役のコンテナに TRACEPARENT として渡す


def _tests_passed(task: TaskSpec) -> str:
    if task.fail_base:
        return (
            f"テストが、この機能の実装が無い状態（{task.fail_base[:12]}。機能の設計物と土台だけのコミット）"
            "に重ねても通ってしまった。機能の動きを確かめていないテストかもしれない。\n\n"
        )
    return "テストが、実装の前に通ってしまった。何も検査していないテストかもしれない。\n\n"


DOCS_NOTE_LIMIT = 300


def pr_body(task_id: str, title: str, issue: int, docs_note: str) -> str:
    """PR の本文。docs_note があれば「文書の変更なし：<理由>」を 1 行で足す（CI の文書の鮮度の検査が読む。#158）。"""
    body = f"Buildia のタスク {task_id}：{title}\n\nCloses #{issue}"
    note = " ".join(docs_note.split())[:DOCS_NOTE_LIMIT]
    return f"{body}\n\n文書の変更なし：{note}" if note else body


def _with_feedback(prompt: str, feedback: str) -> str:
    if not feedback:
        return prompt
    return f"{prompt}\n\n## 前の回からの知らせ（直してほしいこと）\n\n{feedback[-FEEDBACK_LIMIT:]}"


def with_setup(project: ProjectInfo | None, command: str) -> str:
    """プロダクトの setup_command（依存を入れる）を先に動かす。新しい作業ツリーには node_modules などが無いため。"""
    if project is None or not project.setup_command:
        return command
    return f"( {project.setup_command} ) && ( {command} )"


class Runner:
    def __init__(  # noqa: PLR0913 - 差し替えられる部品を受け取るため
        self,
        store: StateStore,
        repo: Path,
        home: Path,
        executor: Executor,
        *,
        forge: Forge | None = None,
        max_parallel: int = 2,
        base: str = "main",
        backoff: Callable[[int], float] = backoff_s,
        sleep: Callable[[float], None] = time.sleep,
        poll_s: float = 20.0,
        memory_probe: Callable[[], float | None] | None = None,
        min_free_mb: float = 2048,
        memory_wait_s: float = 10.0,
        build_tasks: TaskBuilder = feature_tasks,
        idle_s: float = 2.0,
        ci_start_timeout_s: float = 600.0,
        make_interview: Callable[[str, str], TaskSpec] = interview_task,
        start_feature: Callable[[str, str, str], TaskSpec] = feature_flow,
        make_improvement: ImprovementBuilder = improvement_task,
        make_dependency: DependencyBuilder = dependency_task,
        signal_poll_s: float = 300.0,
        slots: threading.BoundedSemaphore | None = None,
        name: str = "runner",
        daily_limit: int | None = None,
        daily_window_s: float = DAY_S,
        take_dependabot: bool = True,
        reload_settings: Callable[[], ProductInfo | None] | None = None,
        on_repo_gone: Callable[[str], None] | None = None,
        disk_probe: Callable[[], DiskReading] | None = None,
        disk_check_s: float = 60.0,
        disk_wait_s: float = 60.0,
        telemetry: TelemetrySink = NULL_TELEMETRY,
        config_version: str | None = None,
        product: str | None = None,
        config_diff: ConfigDiff | None = None,
        deliverer: Deliverer | None = None,
    ) -> None:
        self.store = store
        self.deliverer = deliverer  # 配達先（M23、基本設計書 11.10）。無ければ配達しない
        if config_diff is not None and config_diff != ConfigDiff():
            # 人が採用した本番の設定の差分（docs/evaluation.md）。どのタスクも、読み出すときに当てる
            store.spec_transform = partial(apply_config, diff=config_diff)
        self.repo = repo
        self.home = home
        self.executor = executor
        self.forge = forge
        self.max_parallel = max_parallel
        self.base = base
        self.backoff = backoff
        self.sleep = sleep
        self.poll_s = poll_s
        self.memory_probe = memory_probe
        self.min_free_mb = min_free_mb
        self.memory_wait_s = memory_wait_s
        self.build_tasks = build_tasks
        self.idle_s = idle_s
        self.ci_start_timeout_s = ci_start_timeout_s
        self.make_interview = make_interview
        self.start_feature = start_feature
        self.make_improvement = make_improvement
        self.make_dependency = make_dependency
        self.signal_poll_s = signal_poll_s
        self.slots = slots  # ほかのプロダクトのランナーと分け合うコンテナの枠（fleet。基本設計書 8.2 節）
        self.name = name
        # 回り続けない仕組み（基本設計書 11.5 節）
        self.daily_limit = daily_limit  # None なら数えない
        self.daily_window_s = daily_window_s
        self.take_dependabot = take_dependabot
        self.reload_settings = reload_settings  # 人が API で変えた設定（product.json）を、入口を見るたびに読み直す
        self.on_repo_gone = on_repo_gone
        self.disk_probe = disk_probe
        self.disk_check_s = disk_check_s
        self.disk_wait_s = disk_wait_s
        self.telemetry = telemetry  # 観測（SQLite のスパンと同じものを送る。docs/observability.md）
        self.config_version = config_version
        self.last_seen: float | None = None  # 前に動いていたときの最後の生きている印（入口が起こす前に読む）
        self.product = product or name  # 観測のバージョンの印に入れるプロダクトの名前
        self._disk: tuple[float, str | None] | None = None  # 測った時刻と、そのときの知らせ
        self._signals_at = 0.0
        self.stop = threading.Event()

    # 準備と片付け

    def _has_origin(self) -> bool:
        return bool(git.remote_url(self.repo, "origin"))

    def _main_ref(self) -> str:
        return f"origin/{self.base}" if self.forge is not None or self._has_origin() else self.base

    def _stack_branch(self, task: TaskSpec) -> str | None:
        """積む先のブランチ。積む先がもう main にマージされていれば None（main から始める）。"""
        if task.stack_on is None or self.store.task_state(task.stack_on).status == "done":
            return None
        return self.store.task_spec(task.stack_on).branch()

    def _worktree(self, task: TaskSpec) -> Path:
        if task.nodes[0].kind == "interview":
            path = self.home / "interviews" / task.task_id  # 対話はプロダクトのリポジトリを使わない
            if not path.exists():
                git.init_repo(path)
            return path
        path = self.home / "work" / task.task_id
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            base = self._stack_branch(task) or task.start_from or self.base
            if self.forge is not None:
                self.forge.fetch(self.repo)
                base = f"origin/{base}"
            elif self._has_origin():
                git.fetch(self.repo, "origin")
                base = f"origin/{base}"
            git.add_worktree(self.repo, path, branch=task.branch(), base=base)
        self._seed(task, path)
        return path

    def _seed(self, task: TaskSpec, worktree: Path) -> None:
        """入力のファイル（要求書など）を置いてコミットする。途中で止まっても、次に呼ばれたときに置き直す。"""
        stale = {
            rel: text
            for rel, text in task.seed.items()
            if not (worktree / rel).exists() or (worktree / rel).read_text(encoding="utf-8") != text
        }
        if not stale:
            return
        for rel, text in stale.items():
            (worktree / rel).parent.mkdir(parents=True, exist_ok=True)
            (worktree / rel).write_text(text, encoding="utf-8")
        docsite.render_changed(worktree, list(stale))
        git.commit_all(worktree, f"docs(buildia): {task.task_id} の入力（{', '.join(sorted(stale))}）")

    def _recover(self) -> None:
        # 落ちたランナーのコンテナは動き続けている。作業ツリーを戻す前に止めて消す（戻したあとに書かれないように）
        if (interrupted := self.store.running_run_ids()) and isinstance(self.executor, Cleanable):
            self.executor.cleanup(interrupted)
        resumed = self.store.recover()
        for task_id in resumed:
            worktree = self.home / "work" / task_id
            if worktree.exists():
                git.discard_changes(worktree)
            log.info("中断していた %s を、最後のノードの切れ目から動かし直す", task_id)
        if resumed and self.last_seen is not None:  # SLO「落ちても 2 分以内に続きから戻る」
            self._event(RUNNER_RECOVERED, {RECOVERY_DURATION: max(0.0, time.time() - self.last_seen)})

    # トレース

    def _open_spans(self) -> None:
        for plan_id, trace_id, span_id in self.store.plans():
            span = self.store.span(span_id)
            if span is None:
                self.store.put_span(
                    Span(
                        trace_id=trace_id,
                        span_id=span_id,
                        parent_span_id=self.store.plan_parent(plan_id),
                        name=f"plan {plan_id}",
                        start_ns=time.time_ns(),
                    )
                )
            elif span.end_ns is not None:
                self.store.put_span(span.model_copy(update={"end_ns": None, "status": "unset"}))

    def _close_spans(self) -> None:
        """動かせるものが無くなったら、計画のスパンを閉じる。すべて終わっていれば ok、残りがあれば error。

        計画のスパンには、その計画の仕事の単位のトレース（タスクの試行）へのリンクを付ける（#136）。
        """
        statuses = {t.status for t in self.store.tasks()}
        status = "ok" if statuses <= {"done"} else "error"
        for plan_id, _, span_id in self.store.plans():
            span = self.store.span(span_id)
            if span is not None and span.end_ns is None:
                links = [SpanLink(trace_id=s.trace_id, span_id=s.span_id) for s in self.store.linked_to(span_id)]
                ended = span.model_copy(update={"end_ns": time.time_ns(), "status": status, "links": links})
                self._put_span(ended, plan_id)

    def _attempt_trace(self, task_id: str) -> tuple[str, str]:
        """今の試行のトレースと、その根のスパン（仕事の単位。#136）。無ければ作る。

        根のスパンは親を持たず、機能（計画）のスパンへのリンクを持つ。計画のスパンからは、閉じるときにリンクし返す。
        """
        progress = self.store.progress(task_id)
        if progress.trace_id and progress.trace_span:
            return progress.trace_id, progress.trace_span
        plan_trace, plan_span, _ = self.store.plan_trace(task_id)
        trace_id, span_id = new_trace_id(), new_span_id()
        self.store.put_span(
            Span(
                trace_id=trace_id,
                span_id=span_id,
                parent_span_id=None,
                name=f"task {task_id}",
                start_ns=time.time_ns(),
                attributes={ATTEMPT: progress.attempt},
                links=[SpanLink(trace_id=plan_trace, span_id=plan_span)],
            )
        )
        self.store.set_progress(task_id, replace(progress, trace_id=trace_id, trace_span=span_id))
        return trace_id, span_id

    def _task_span(self, task_id: str) -> None:
        self._attempt_trace(task_id)

    def _end_task(self, task_id: str, status: str) -> None:
        """今の試行のトレースを閉じる。次に動かすときは、新しいトレースになる。"""
        progress = self.store.progress(task_id)
        span = self.store.span(progress.trace_span) if progress.trace_span else None
        if span is not None and span.end_ns is None:
            self._put_span(span.model_copy(update={"end_ns": time.time_ns(), "status": status}), task_id=task_id)
        self.store.set_progress(task_id, replace(self.store.progress(task_id), trace_id=None, trace_span=None))

    def _event(self, name: str, attributes: Attributes, task_id: str | None = None) -> None:
        """SLO の出来事を送る（docs/slo.md）。観測が落ちても、仕事は止めない。"""
        try:
            self.telemetry.event(name, attributes, self._stamp(task_id=task_id))
        except Exception:
            log.exception("観測に出来事を送れなかった（%s）", name)

    def _stamp(self, plan_id: str | None = None, task_id: str | None = None) -> VersionStamp:
        """観測の約束 1：バージョンの印。"""
        attempt = self.store.progress(task_id).attempt if task_id else None
        if task_id and plan_id is None:
            plan_id = self.store.plan_of(task_id)
        return VersionStamp(
            product=self.product,
            feature_id=plan_id,
            task_id=task_id,
            attempt=attempt,
            config_version=self.config_version,
        )

    def _put_span(
        self, span: Span, plan_id: str | None = None, task_id: str | None = None, verdicts: Sequence[Verdict3] = ()
    ) -> None:
        """終わったスパンを SQLite に書き、同じものを観測にも送る（移るあいだは両方。観測の設計の移り方 2）。"""
        self.store.put_span(span)
        stamp = self._stamp(plan_id, task_id)
        evaluations = [
            EvaluationResult(
                name=name,
                label=label,
                explanation=explanation,
                evaluator_kind="gate",
                evaluator_version=GATE_VERSION,
                stamp=stamp,
            )
            for name, label, explanation in verdicts
        ]
        try:
            self.telemetry.span(span, stamp, evaluations)
        except Exception:  # 観測が落ちても、仕事は止めない
            log.exception("観測にスパンを送れなかった（%s）", span.name)

    @contextlib.contextmanager
    def _in_task(self, task_id: str) -> Iterator[None]:
        """タスクのスパンの中にいることにする（ログとトレースを突き合わせるため）。"""
        trace_id, task_span = self._attempt_trace(task_id)
        with _inside(trace_id, task_span):
            yield

    def _run_span(
        self,
        task_id: str,
        name: str,
        start_ns: int,
        ok: bool,
        attrs: dict[str, str | int | float | bool],
        verdicts: Sequence[Verdict3] = (),
        span_id: str | None = None,
    ) -> None:
        trace_id, task_span = self._attempt_trace(task_id)
        self._put_span(
            Span(
                trace_id=trace_id,
                span_id=span_id or new_span_id(),
                parent_span_id=task_span,
                name=name,
                start_ns=start_ns,
                end_ns=time.time_ns(),
                status="ok" if ok else "error",
                attributes=attrs,
            ),
            task_id=task_id,
            verdicts=verdicts,
        )

    # 進み方

    def _passed(self, task_id: str, progress: Progress) -> None:
        task = self.store.task_spec(task_id)
        node = task.nodes[self.store.task_state(task_id).next_node].name
        self.store.set_progress(task_id, on_success(progress, node))
        self.store.set_unknown_reset_count(0)
        if self.store.advance(task_id):
            self._end_task(task_id, "ok")
            log.info("%s：終わった", task_id)
            self._close_finished_features()

    def _close_finished_features(self) -> None:
        """機能の追加に回した入口の Issue を、その機能のタスクがすべて終わったら閉じる（11.4 節）。"""
        if self.forge is None:
            return
        states = self.store.tasks()
        for row in self.store.improvements():
            if row.verdict != "feature" or row.task_id is None:
                continue
            mine = [t for t in states if t.task_id == row.task_id or t.task_id.startswith(f"{row.task_id}-")]
            if mine and all(t.status == "done" for t in mine) and any(t.task_id == row.task_id for t in mine):
                self.forge.close_issue(row.issue, f"Buildia：機能 {row.task_id} のタスクがすべて main に入った。")
                self.store.set_improvement(row.issue, "feature_done", row.task_id)
                opened = self.store.progress(row.task_id).issue_opened_at
                if opened is not None:
                    seconds = max(0.0, time.time() - opened)
                    self.telemetry.issue_lead_time(seconds, "feature", self._stamp(plan_id=row.task_id))
                log.info("機能 %s が終わったので、入口の Issue #%d を閉じた", row.task_id, row.issue)

    def _failed(self, task: TaskSpec, node_index: int, kind: str, detail: str, infra: bool = False) -> Decision:
        progress = self.store.progress(task.task_id)
        fp = fingerprint(kind, detail)
        decision = on_failure(task, node_index, progress, fp, detail, infra=infra)
        self.store.add_failure(task.task_id, task.nodes[node_index].name, fp.kind, fp.id, detail, time.time())
        log.info("%s：%s", task.task_id, decision.reason)
        worktree = self.home / "work" / task.task_id
        if decision.action == "new_attempt" and decision.progress.attempt_base and worktree.exists():
            git.reset_hard(worktree, decision.progress.attempt_base)
        if decision.action == "new_attempt":
            self._end_task(task.task_id, "error")  # この試行のトレースを閉じる。次の試行は新しいトレース
            decision = replace(decision, progress=replace(decision.progress, trace_id=None, trace_span=None))
        self.store.set_progress(task.task_id, decision.progress)
        if decision.action == "human":
            self._to_human(task.task_id, decision.node_index, fp.kind)
            if self.forge and decision.progress.issue_number:
                self.forge.comment(
                    decision.progress.issue_number, f"人の確認待ち：{decision.reason}\n\n```\n{detail[-3000:]}\n```"
                )
        else:
            self.store.go_to(task.task_id, decision.node_index)
        return decision

    def _to_human(self, task_id: str, node_index: int, kind: str) -> None:
        """人の確認待ちにして、この試行のトレースを閉じ、止まった数を送る（kind はフィンガープリントの種類）。"""
        self.store.go_to(task_id, node_index, "waiting_human")
        self._end_task(task_id, "error")
        self.telemetry.stopped_for_human(kind, self._stamp(task_id=task_id))

    # コンテナを使うノード

    def _launch(self, task_id: str) -> Launched:
        state = self.store.task_state(task_id)
        task = self.store.task_spec(task_id)
        node = task.nodes[state.next_node]
        worktree = self._worktree(task)
        self._task_span(task_id)
        progress = self.store.progress(task_id)
        if (
            node.kind == "agent"
            and progress.attempt_base is None
            and any(n.kind == "ci" and n.back_to == node.name for n in task.nodes)
        ):
            # 実装の前のコミットを覚えておく（新しい試行は、ここからやり直す）
            self.store.set_progress(task_id, replace(progress, attempt_base=git.head(worktree)))
        run_id = self.store.start_run(task_id, state.next_node, node.name)
        role = node.role or RoleSpec(name=task.role_name(state.next_node), writable=[])
        prompt = node.prompt
        if node.kind in ("interview", "research"):
            prompt = self._interview_prompt(task_id, node, worktree)
        if node.kind == "sync":
            role = role.model_copy(update={"writable": list(progress.conflicts)})
            files = "\n".join(f"- {f}" for f in progress.conflicts)
            prompt = f"{prompt}\n\n## コンフリクトしたファイル（書いてよいのはここだけ）\n\n{files}"
        run_span = new_span_id()
        spec = RunSpec(
            run_id=run_id,
            task_id=task_id,
            role=role,
            prompt=_with_feedback(prompt, progress.feedback),
            fake_script=node.fake_script,
            node=node.name,
            attempt=self.store.attempt_of(run_id),
            aws=task.aws,
            traceparent=format_traceparent(self._attempt_trace(task_id)[0], run_span),
        )
        log.info("%s を起こす（%s）", run_id, role.name if node.kind == "agent" else node.kind)
        gate_tree = None
        if node.kind == "tests_must_fail" and task.fail_base:
            gate_tree = self._gate_tree(task, worktree)
        return Launched(task_id, run_id, spec, node, worktree, time.time_ns(), gate_tree, run_span)

    def _gate_tree(self, task: TaskSpec, worktree: Path) -> Path:
        """この機能の実装が無い状態（fail_base）に、このタスクの役が書いたもの（テストと設計書）だけを重ねる。

        重ねるのは、ゲートより前の役が書いてよい場所にあり、今のブランチの元（積む先のブランチか main）と
        中身が違うファイル。積む先のブランチの実装は重ねない（M7 の Mac の確かめで、ゲートが回り続けた）。
        """
        assert task.fail_base
        path = self.home / "work" / f"{task.task_id}-before"  # Colima がマウントできるよう、home の下に置く
        git.add_detached(self.repo, path, task.fail_base)
        gate = next(i for i, n in enumerate(task.nodes) if n.kind == "tests_must_fail")
        writable = [w for n in task.nodes[:gate] if n.role for w in n.role.writable]
        changed = set(git.differs_from(worktree, self._base_ref(task))) | set(git.changed_files(worktree))
        ours = [rel for rel in changed if not out_of_scope([rel], writable, [])]
        for rel in sorted(ours):
            source, target = worktree / rel, path / rel
            if source.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            elif target.exists():
                target.unlink()
        return path

    def _base_ref(self, task: TaskSpec) -> str:
        """このタスクのブランチの元：積む先のブランチ（まだマージされていなければ）か main。"""
        branch = self._stack_branch(task) or self.base
        return f"origin/{branch}" if self.forge is not None or self._has_origin() else branch

    def _run(self, launched: Launched) -> RunRecord:
        run_dir = self.home / "runs" / launched.run_id
        if launched.node.kind == "tests_must_fail":
            assert isinstance(self.executor, Checker)
            assert launched.node.command
            started = time.monotonic()
            code, output = self.executor.check(
                launched.run_id,
                with_setup(self._project(launched.worktree), launched.node.command),
                launched.gate_tree or launched.worktree,
                run_dir,
                aws=launched.spec.aws,
            )
            # 実装の前なので、テストは落ちるのが正しい（何も検査しないテストを防ぐ）
            return RunRecord(
                run_id=launched.run_id,
                task_id=launched.task_id,
                role=launched.spec.role.name,
                verdict="passed" if code != 0 else "agent_error",
                exit_code=code,
                changed_files=[],
                out_of_scope=[],
                outcomes=[],
                summary=output,
                duration_s=round(time.monotonic() - started, 2),
            )
        return self.executor(launched.spec, launched.worktree, run_dir)

    def _crashed(self, launched: Launched, exc: BaseException) -> RunRecord:
        git.discard_changes(launched.worktree)
        return RunRecord(
            run_id=launched.run_id,
            task_id=launched.task_id,
            role=launched.spec.role.name,
            verdict="container_error",
            exit_code=None,
            changed_files=[],
            out_of_scope=[],
            outcomes=[],
            summary=f"{type(exc).__name__}: {exc}",
            duration_s=round((time.time_ns() - launched.started_ns) / 1e9, 2),
        )

    def _settle(self, launched: Launched, future: Future[RunRecord]) -> None:
        with self._in_task(launched.task_id):
            self._settle_in_task(launched, future)

    def _settle_in_task(self, launched: Launched, future: Future[RunRecord]) -> None:
        try:
            record = future.result()
        except Exception as exc:
            log.exception("%s の実行でランナーの側が失敗した", launched.run_id)
            record = self._crashed(launched, exc)
        self.store.finish_run(launched.run_id, record)
        if record.memory_peak_mb is not None:
            self.telemetry.container_memory(record.memory_peak_mb, record.role, self._stamp(task_id=launched.task_id))
        if launched.gate_tree is not None:
            git.remove_worktree(self.repo, launched.gate_tree)
        attrs: dict[str, str | int | float | bool] = {
            "verdict": record.verdict,
            "role": record.role,
            "node": launched.spec.node,
            "attempt": launched.spec.attempt,
            "duration_s": record.duration_s,
        }
        if record.usage:
            attrs |= {f"tokens.{k}": v for k, v in record.usage.model_dump().items()}
        if record.executor:
            attrs[EXECUTOR] = record.executor
        if record.session_url:
            attrs[CLOUD_SESSION_URL] = record.session_url
        verdicts: list[Verdict3] = []
        if record.verdict != "rate_limited":  # 利用枠の待ちは関門の判定ではない
            verdicts.append(("run", "pass" if record.verdict == "passed" else "fail", record.verdict))
        self._run_span(
            launched.task_id,
            f"run {launched.run_id}",
            launched.started_ns,
            record.verdict == "passed",
            attrs,
            verdicts,
            span_id=launched.span_id,
        )
        log.info("%s：%s", launched.run_id, record.verdict)

        task = self.store.task_spec(launched.task_id)
        index = task.index_of(launched.node.name)
        passed = {
            "review": lambda: self._reviewed(task, index, record),
            "interview": lambda: self._listened(task, index, launched, record),
            "research": lambda: self._researched(task, index, launched, record),
            "file": lambda: self._filed(task, index, launched, record),
            "plan": lambda: self._planned(task, index, launched.worktree, record),
            "sync": lambda: self._resolved(task, index, launched),
            "agent": lambda: self._agent_passed(task, index, launched, record),
        }
        if record.verdict == "passed":
            passed.get(
                launched.node.kind, lambda: self._passed(launched.task_id, self.store.progress(launched.task_id))
            )()
        elif record.verdict == "rate_limited":
            self._rate_limited(record)
            self.store.set_task_status(launched.task_id, "pending")
        elif launched.node.kind == "tests_must_fail":
            self._failed(task, index, "tests_passed", _tests_passed(task) + record.summary)
        else:
            detail = "\n".join(
                [record.summary]
                + [
                    f"範囲の外のファイル（変更は捨てた）：{', '.join(record.out_of_scope)}"
                    if record.out_of_scope
                    else ""
                ]
                + [o.error or "" for o in record.outcomes if not o.ok]
            ).strip()
            self._failed(task, index, record.verdict, detail or record.verdict)

    def _agent_passed(self, task: TaskSpec, index: int, launched: Launched, record: RunRecord) -> None:
        """役が合格した：戻り道か確かめ、書式を整え、設計物の HTML を作って、コミットする。"""
        if launched.node.blame_to and self._blamed(task, index, launched, record):
            return
        self._remember_docs_note(launched.task_id, record)
        if problem := self._format(launched, record.changed_files):
            git.discard_changes(launched.worktree)
            self._failed(task, index, "format", problem)
            return
        # 設計物を変えたら、人が読む HTML も同じコミットに入れる（正本と食い違わないように）
        docsite.render_changed(launched.worktree, record.changed_files)
        git.commit_all(launched.worktree, f"chore(buildia): {launched.task_id} {launched.spec.node}")
        if problem := self._missing_docs_note(task, launched, record):
            self._failed(task, index, "docs_note", problem)
            return
        self._passed(launched.task_id, self.store.progress(launched.task_id))

    def _missing_docs_note(self, task: TaskSpec, launched: Launched, record: RunRecord) -> str:
        """実装役がコードだけを変えて、文書を直さない理由も返さなかったら、その知らせ（#246）。

        本物の GitHub は、PR の本文だけを直しても同じコミットの CI を動かし直さない。だから理由は最初の push
        までに要る。PR を作る前に実装役へ戻す（CI を待たない）。
        """
        try:
            ImplementationReport.model_validate(record.structured)
        except ValidationError:
            return ""  # 実装役の答えではない
        pr = next((n for n in task.nodes if n.kind == "pull_request"), None)
        if self.forge is None or pr is None:
            return ""
        base = self._stack_branch(task) or self.base
        if not needs_docs_note(self._changed(launched.worktree, base)):
            return ""
        if self.store.progress(task.task_id).docs_note or pr.docs_note:
            return ""
        return (
            "コードを変えたのに、プロダクトの文書（docs/ の下。docs/baton/ を除く）を直しておらず、直さない理由"
            "（答えの docs_unchanged）も無い。文書を直すか、docs_unchanged に理由を 1 行で書く"
        )

    def _remember_docs_note(self, task_id: str, record: RunRecord) -> None:
        """実装役の答えの docs_unchanged を覚える（次の PR の本文に入れる。#158）。答えるたびに置き換える。"""
        try:
            report = ImplementationReport.model_validate(record.structured)
        except ValidationError:
            return
        progress = self.store.progress(task_id)
        self.store.set_progress(task_id, replace(progress, docs_note=report.docs_unchanged))

    def _docs_note(self, task: TaskSpec, node: NodeSpec, worktree: Path, base: str) -> str:
        """PR の本文に入れる、文書を直さない理由。差分にコードがあり、プロダクトの文書が無いときだけ（#158）。"""
        if not needs_docs_note(self._changed(worktree, base)):
            return ""
        return self.store.progress(task.task_id).docs_note or node.docs_note

    def _changed(self, worktree: Path, base: str) -> list[str]:
        """PR の差分になるファイル（積む先か main から枝分かれしてから）。"""
        try:
            return git.changed_since(worktree, f"origin/{base}")
        except subprocess.CalledProcessError:
            return git.changed_since(worktree, self._main_ref())

    def _blamed(self, task: TaskSpec, index: int, launched: Launched, record: RunRecord) -> bool:
        """役が「テストが誤り」と返したら、変更を捨てて、実装の前に戻し、テスト作成役に戻す（戻り道）。"""
        try:
            report = ImplementationReport.model_validate(record.structured)
        except ValidationError:
            return False  # 答えの形が無い・違う（構造化した出力を持たない役など）。ふつうに進める
        if report.status != "tests_wrong":
            return False
        progress = self.store.progress(task.task_id)
        decision = on_blame(task, index, progress, report.explanation, report.wrong_tests)
        log.info("%s：%s", task.task_id, decision.reason)
        git.discard_changes(launched.worktree)
        if decision.action == "back" and progress.attempt_base:
            git.reset_hard(launched.worktree, progress.attempt_base)
        self.store.set_progress(task.task_id, decision.progress)
        if decision.action == "human":
            self._to_human(task.task_id, decision.node_index, "tests_wrong")
            if self.forge and progress.issue_number:
                self.forge.comment(progress.issue_number, f"人の確認待ち：{decision.reason}\n\n{report.explanation}")
        else:
            self.store.go_to(task.task_id, decision.node_index)
        return True

    @staticmethod
    def _project(worktree: Path) -> ProjectInfo | None:
        try:
            return ProjectInfo.model_validate_json((worktree / PROJECT_FILE).read_text(encoding="utf-8"))
        except (OSError, ValidationError):
            return None

    def _format(self, launched: Launched, changed: list[str]) -> str | None:
        """プロダクトの format_command（project.json）をかける。直せないエラーが残れば、その知らせを返す。

        書式は決まった手順なので、役の注意に任せずプログラムがかける。効かせるのは、このタスクで変えたファイル
        （この役の変更と、このブランチのコミット）だけ。ほかのファイルへの変更は戻す。
        前の役のファイルにもかけ直すのは、lint の答えが、あとの役の変更で変わることがあるため（import の並べ方は、
        import する先のモジュールがあるかで変わる。M5 の Mac の確かめで、テストのファイルが実装のあとに CI で落ちた）。
        """
        project = self._project(launched.worktree)
        if project is None:
            return None  # 土台ができる前（要件定義・基本設計）は、整えない
        if not project.format_command or not changed or all(c.startswith("docs/baton/") for c in changed):
            return None  # Buildia の設計書だけの変更には、プロダクトの書式の検査をかけない
        if not isinstance(self.executor, Checker):
            raise RuntimeError("書式を整えるには、コマンドを動かせる executor（Checker）が要る")
        code, output = self.executor.check(
            f"{launched.run_id}-format",
            # ruff のキャッシュは使わない。作業ツリーの .ruff_cache に古い「問題なし」が残ると、前の役のファイルを
            # 見直さない（#248）
            f"export RUFF_NO_CACHE=true && {with_setup(project, project.format_command)}",
            launched.worktree,
            self.home / "runs" / launched.run_id / "format",
            aws=False,
            writable=True,
        )
        ours = set(changed) | set(git.changed_since(launched.worktree, self._main_ref()))
        if others := sorted(set(git.changed_files(launched.worktree)) - ours):
            git.restore(launched.worktree, others)
        if code != 0:
            return "書式と lint の検査で、自動で直せないエラーが残った。直してください。\n\n" + output[-FEEDBACK_LIMIT:]
        return None

    def _resolved(self, task: TaskSpec, index: int, launched: Launched) -> None:
        """コンフリクト解消役が終わった。印が残っていなければ、書式を整えてコミットして push し、CI からやり直す。"""
        worktree = launched.worktree
        progress = self.store.progress(task.task_id)
        if left := git.with_markers(worktree, progress.conflicts):
            git.discard_changes(worktree)
            self._failed(task, index, "conflict_markers", f"コンフリクトの印が残っている：{', '.join(left)}")
            return
        if problem := self._format(launched, git.changed_files(worktree)):
            git.discard_changes(worktree)
            self._failed(task, index, "format", problem)
            return
        git.commit_all(worktree, f"chore(buildia): {task.task_id} コンフリクトを解消")
        self._push_synced(task, index, replace(progress, conflicts=[]))

    def _push_synced(self, task: TaskSpec, index: int, progress: Progress) -> None:
        """main を取り込んだ先端を push し、PR のベースを main にして、CI からやり直す。"""
        assert self.forge is not None
        sha = self.forge.push(self.home / "work" / task.task_id, task.branch())
        if progress.pr_number and progress.pr_base != self.base:
            self.forge.set_pr_base(progress.pr_number, self.base)
        node = task.nodes[index]
        back = task.index_of(node.back_to) if node.back_to else index
        self.store.set_progress(task.task_id, replace(on_success(progress, node.name), head_sha=sha, pr_base=self.base))
        self.store.go_to(task.task_id, back)

    def _reviewed(self, task: TaskSpec, index: int, record: RunRecord) -> None:
        try:
            found = Findings.model_validate(record.structured)
        except ValidationError:
            self._failed(task, index, "review_output", f"レビューの出力が形に合わない：{record.structured!r}"[:2000])
            return
        musts = [f"{f.where}：{f.what}" for f in found.findings if f.level == "must"]
        decision = on_review(task, index, self.store.progress(task.task_id), musts)
        log.info("%s：%s", task.task_id, decision.reason)
        if decision.action == "pass":
            self._passed(task.task_id, decision.progress)
        else:
            self.store.set_progress(task.task_id, decision.progress)
            self.store.go_to(task.task_id, decision.node_index)

    # 要求定義の対話（M6）

    def _take_interviews(self) -> None:
        """サーバーが inbox に置いた、人の発言と「この要求書で始める」を拾う。"""
        for item in interviews.take(self.home):
            if item.kind == "message":
                self._heard(item)
            else:
                self._start_from_interview(item)

    def _heard(self, item: InboxItem) -> None:
        iid = item.interview_id
        if self.store.interview(iid) is None:
            self.store.load_plan(
                Plan(plan_id=iid, tasks=[self.make_interview(iid, item.title or iid)], traceparent=item.traceparent)
            )
            self.store.ensure_interview(iid, item.title or iid)
        if self.store.interview(iid).feature_id:  # type: ignore[union-attr]
            log.warning("%s はもう機能を始めた。発言は受け取らない", iid)
            return
        self.store.add_interview_message(iid, "human", item.text)
        self.store.update_interview(iid, research_count=0, questions=[])
        self._end_task(iid, "ok")  # 人の発言 1 つへの答えが、1 つのトレース（仕事の単位。#136）
        self.store.go_to(iid, 0)  # 聞き手から
        log.info("%s：人の発言を受けた", iid)

    def _start_from_interview(self, item: InboxItem) -> None:
        iid = item.interview_id
        interview = self.store.interview(iid)
        draft = self.home / "interviews" / iid / "request.md"
        if interview is None or interview.feature_id or not draft.exists():
            log.warning("%s：始められない（対話が無い、もう始めた、または要求書の下書きが無い）", iid)
            return
        if self.store.task_state(iid).status == "running":
            log.warning("%s：聞き手が動いている間は始めない", iid)
            return
        feature_id = self._next_feature_id()
        title = item.title or interview.title
        self.store.load_plan(
            Plan(
                plan_id=feature_id,
                tasks=[self.start_feature(feature_id, title, draft.read_text(encoding="utf-8"))],
                traceparent=item.traceparent,
            )
        )
        self.store.update_interview(iid, feature_id=feature_id)
        self.store.go_to(iid, 0, "done")
        log.info("%s の要求書で、機能 %s を始めた", iid, feature_id)

    def _next_feature_id(self) -> str:
        taken = {t.task_id for t in self.store.tasks()}
        number = 1
        while f"F{number:03d}" in taken:
            number += 1
        return f"F{number:03d}"

    def _interview_prompt(self, task_id: str, node: NodeSpec, folder: Path) -> str:
        interview = self.store.interview(task_id)
        assert interview is not None
        if node.kind == "research":
            questions = "\n".join(f"- {q}" for q in interview.questions)
            return Template(node.prompt).safe_substitute(questions=questions)
        names = {"human": "人", "listener": "聞き手", "researcher": "調査役"}
        talk = "\n\n".join(
            f"### {names.get(m.speaker, m.speaker)}\n\n{m.text}" for m in self.store.interview_messages(task_id)
        )
        draft = folder / "request.md"
        current = draft.read_text(encoding="utf-8") if draft.exists() else "（まだ無い）"
        return f"{node.prompt}\n\n## 今までの対話\n\n{talk}\n\n## 今の要求書の下書き\n\n{current}"

    def _listened(self, task: TaskSpec, index: int, launched: Launched, record: RunRecord) -> None:
        """聞き手の答え：下書きを置いてコミットし、返事を残す。調べ物があれば調査役へ、無ければ人の返事を待つ。"""
        try:
            answer = ListenerTurn.model_validate(record.structured)
        except ValidationError as exc:
            self._failed(task, index, "listener_output", f"聞き手の出力が形に合わない：{exc}"[:2000])
            return
        (launched.worktree / "request.md").write_text(answer.request, encoding="utf-8")
        git.commit_all(launched.worktree, f"docs(buildia): {task.task_id} 要求書の下書き")
        self.store.add_interview_message(task.task_id, "listener", answer.reply)
        interview = self.store.interview(task.task_id)
        assert interview is not None
        self.store.update_interview(task.task_id, ready=answer.ready)
        self.store.set_progress(task.task_id, on_success(self.store.progress(task.task_id), launched.node.name))
        if answer.research and interview.research_count < MAX_RESEARCH_PER_MESSAGE:
            self.store.update_interview(task.task_id, questions=answer.research)
            self.store.go_to(task.task_id, task.index_of("research"))
        else:
            self.store.go_to(task.task_id, index, "waiting_input")
            self._end_task(task.task_id, "ok")

    def _researched(self, task: TaskSpec, index: int, launched: Launched, record: RunRecord) -> None:
        """調査役のメモを残し（research.md にも足す）、聞き手に戻す。"""
        try:
            notes = ResearchNotes.model_validate(record.structured)
        except ValidationError as exc:
            self._failed(task, index, "research_output", f"調査役の出力が形に合わない：{exc}"[:2000])
            return
        with (launched.worktree / "research.md").open("a", encoding="utf-8") as f:
            f.write(notes.notes.rstrip() + "\n\n")
        git.commit_all(launched.worktree, f"docs(buildia): {task.task_id} 調べたこと")
        self.store.add_interview_message(task.task_id, "researcher", notes.notes)
        interview = self.store.interview(task.task_id)
        assert interview is not None
        self.store.update_interview(task.task_id, research_count=interview.research_count + 1, questions=[])
        self.store.set_progress(task.task_id, on_success(self.store.progress(task.task_id), launched.node.name))
        self.store.go_to(task.task_id, task.index_of("listen"))

    # 継続的改善（M7）

    def take_signals(self, force: bool = False) -> None:
        """プロダクトの入口の Issue を、signal_poll_s ごとに見て仕分ける（基本設計書 11.1 節）。"""
        if self.forge is None or (not force and time.time() < self._signals_at):
            return
        self._signals_at = time.time() + self.signal_poll_s
        self._reload_settings()
        try:
            signals = [s for s in self.forge.signals() if self.store.improvement(int(s["number"])) is None]
            bumps = []
            if self.take_dependabot:
                bumps = [p for p in self.forge.dependabot_prs() if self.store.improvement(int(p["number"])) is None]
            if signals or bumps:
                self.forge.fetch(self.repo)
                if git.show_file(self.repo, self._main_ref(), PROJECT_FILE) is None:
                    log.info("main に %s がまだ無い（取り込みの途中）。入口の Issue は、あとで見る", PROJECT_FILE)
                    return
            for signal in signals:
                if not self._within_daily_limit():
                    return
                self._traced_intake(signal)
                if created := signal.get("created_at"):  # SLO「入口の Issue を 15 分以内に仕分ける」
                    waited = time.time() - datetime.fromisoformat(str(created)).timestamp()
                    self._event(
                        INTAKE_TRIAGED, {INTAKE_DURATION: max(0.0, waited), ISSUE_NUMBER: int(signal["number"])}
                    )
            for pr in bumps:
                if not self._within_daily_limit():
                    return
                dependabot(self.store, self.forge, self.repo, self._main_ref(), pr, self.make_dependency)
        except RepoGoneError as exc:
            log.error("リポジトリが見つからない。このプロダクトを止める：%s", exc)
            if self.on_repo_gone is not None:
                self.on_repo_gone(str(exc))
            self.stop.set()
        except Exception:
            log.exception("入口の Issue を見るのに失敗した。次の回にまた見る")

    def _traced_intake(self, signal: dict[str, Any]) -> None:
        """入口の Issue の仕分け 1 回を、1 つのトレースにする（仕事の単位。#136）。"""
        assert self.forge is not None
        number = int(signal["number"])
        trace_id, span_id, started = new_trace_id(), new_span_id(), time.time_ns()
        ok = False
        try:
            with _inside(trace_id, span_id):
                intake(self.store, self.forge, self.repo, self._main_ref(), signal, self.make_improvement)
            ok = True
        finally:
            row = self.store.improvement(number)
            attrs: dict[str, str | int | float | bool] = {"issue": number}
            if row is not None:
                attrs["verdict"] = row.verdict
            self._put_span(
                Span(
                    trace_id=trace_id,
                    span_id=span_id,
                    parent_span_id=None,
                    name=f"intake #{number}",
                    start_ns=started,
                    end_ns=time.time_ns(),
                    status="ok" if ok else "error",
                    attributes=attrs,
                ),
            )

    def _reload_settings(self) -> None:
        """人が変えた設定（Dependabot の PR を扱うか・1 日の上限。#174）を、入口を見る前に読み直す。"""
        if self.reload_settings is None:
            return
        try:
            info = self.reload_settings()
        except Exception:
            log.exception("プロダクトの設定を読み直せなかった。前の設定のまま続ける")
            return
        if info is not None:
            self.daily_limit = info.daily_limit
            self.take_dependabot = info.dependabot

    def _within_daily_limit(self) -> bool:
        """自動で始めた改善項目と Dependabot のマージが、直近の窓で上限に届いていないか（基本設計書 11.5 節）。"""
        if self.daily_limit is None:
            return True
        since = time.time() - self.daily_window_s
        used = sum(1 for row in self.store.improvements() if row.verdict in COUNTED_VERDICTS and row.at >= since)
        if used < self.daily_limit:
            return True
        log.warning("1 日の上限（%d）に届いた。残りの Issue と PR は、空いたら拾う", self.daily_limit)
        return False

    def _filed(self, task: TaskSpec, index: int, launched: Launched, record: RunRecord) -> None:
        """起票役の答え：直せるものは item.md に書いて次へ。直せないものは、理由を Issue に書いて人の確認待ち。"""
        try:
            item = ImprovementItem.model_validate(record.structured)
        except ValidationError as exc:
            self._failed(task, index, "file_output", f"起票役の出力が形に合わない：{exc}"[:2000])
            return
        progress = self.store.progress(task.task_id)
        if not item.actionable:
            reason = f"起票役：コードを直しても解決しない。{item.reason}"
            if self.forge is not None and progress.issue_number:
                self.forge.comment(progress.issue_number, f"Buildia：{reason}\n\n人の確認を待つ。")
            self.store.set_progress(task.task_id, replace(progress, reason=reason))
            self._to_human(task.task_id, index, "not_actionable")
            return
        signal = (launched.worktree / improvement_folder(task.task_id) / "signal.md").read_text(encoding="utf-8")
        if item.kind == "feature" and run_id_of(signal) is None and progress.issue_number:
            self._feature_from_issue(task, progress.issue_number, signal)
            return
        rel = f"{improvement_folder(task.task_id)}/item.md"
        (launched.worktree / rel).write_text(item_markdown(progress.issue_number or 0, item), encoding="utf-8")
        docsite.render_changed(launched.worktree, [rel])
        git.commit_all(launched.worktree, f"docs(buildia): {task.task_id} 改善項目")
        self._passed(task.task_id, progress)

    def _feature_from_issue(self, task: TaskSpec, issue: int, signal: str) -> None:
        """機能の追加の Issue：Issue を要求書にして、機能を要件定義から始める。改善項目は終える（11.4 節）。"""
        row = self.store.improvement(issue)
        title = row.title if row is not None else task.title
        feature_id = self._next_feature_id()
        self.store.load_plan(Plan(plan_id=feature_id, tasks=[self.start_feature(feature_id, title, signal)]))
        opened = self.store.progress(task.task_id).issue_opened_at  # リードタイムは、機能が終わるまで数える
        self.store.set_progress(feature_id, replace(self.store.progress(feature_id), issue_opened_at=opened))
        self.store.set_improvement(issue, "feature", feature_id)
        reason = f"機能の追加なので、機能 {feature_id} として要件定義から作る"
        self.store.set_progress(task.task_id, replace(self.store.progress(task.task_id), reason=reason))
        self.store.go_to(task.task_id, len(task.nodes), "done")
        self._end_task(task.task_id, "ok")
        if self.forge is not None:
            self.forge.comment(issue, f"Buildia：{reason}。機能のタスクがすべて main に入ったら、この Issue を閉じる。")
        log.info("入口の Issue #%d は機能の追加。%s を始めた", issue, feature_id)

    def _planned(self, task: TaskSpec, index: int, worktree: Path, record: RunRecord) -> None:
        """オーケストレーターの計画を、タスク一覧と照らして検査し、合えばタスクに展開して足す（基本設計書 8.1 節）。"""
        node = task.nodes[index]
        assert node.path is not None
        try:
            plan = ExecPlan.model_validate(record.structured)
        except ValidationError as exc:
            self._failed(task, index, "plan_output", f"計画の出力が形に合わない：{exc}"[:2000])
            return
        try:
            task_list = TaskList.model_validate_json((worktree / node.path).read_text(encoding="utf-8"))
            project = ProjectInfo.model_validate_json((worktree / PROJECT_FILE).read_text(encoding="utf-8"))
        except (OSError, ValidationError) as exc:
            # 前のノードで検査してあるので、ここで落ちるのは役ではなく流れの食い違い。役にやり直させず、人に見てもらう
            reason = f"タスク一覧かプロダクトの約束が読めない：{exc}"[:2000]
            log.error("%s：%s", task.task_id, reason)
            self.store.set_progress(task.task_id, replace(self.store.progress(task.task_id), reason=reason))
            self._to_human(task.task_id, index, "plan_unreadable")
            return
        problems = check_exec_plan(task_list, plan)
        if task_list.feature_id != task.task_id:
            problems.append(f"タスク一覧の feature_id（{task_list.feature_id}）が機能の ID（{task.task_id}）と違う")
        if problems:
            detail = "計画が依存関係と合わない。直してください。\n" + "\n".join(f"- {p}" for p in problems)
            self._failed(task, index, "plan", detail)
            return
        specs = self.build_tasks(task.task_id, task_list, plan, project)
        # 結合タスクのテストは、この機能の実装が無い状態（今の main：設計物と土台だけ）で落ちることを確かめる
        if self.forge is not None:
            self.forge.fetch(self.repo)
        before = git.rev_parse(self.repo, self._main_ref())
        integration = {f"{task.task_id}-{t.id}" for t in task_list.tasks if t.kind == "integration"}
        specs = [s.model_copy(update={"fail_base": before}) if s.task_id in integration else s for s in specs]
        if not self.store.add_tasks(self.store.plan_of(task.task_id), specs):
            log.info("%s：計画のタスクは、もう足してある", task.task_id)
        log.info("%s：計画どおりに %d 個のタスクを足した（%s）", task.task_id, len(specs), plan.reason)
        self._passed(task.task_id, self.store.progress(task.task_id))

    def _rate_limited(self, record: RunRecord) -> None:
        if record.resets_at is not None:
            until, reason = record.resets_at, "利用枠の上限（戻る時刻つき）"
        else:
            n = self.store.unknown_reset_count()
            until, reason = time.time() + self.backoff(n), "利用枠の上限（戻る時刻が分からない）"
            self.store.set_unknown_reset_count(n + 1)
        current = self.store.blocked_until() or 0
        self.store.set_blocked_until(max(until, current), reason)
        log.info("利用枠の上限。%.1f 秒待つ", max(until, current) - time.time())
        self.telemetry.wait("rate_limit", max(0.0, max(until, current) - time.time()), self._stamp())

    # コンテナを使わないノード（GitHub）

    def _program(self, task: TaskSpec, node_index: int) -> None:
        with self._in_task(task.task_id):
            self._program_in_task(task, node_index)

    def _program_in_task(self, task: TaskSpec, node_index: int) -> None:
        """コンテナを使わないノード。GitHub との通信の失敗は、CI の失敗として数えず、少し待ってやり直す。"""
        node = task.nodes[node_index]
        started = time.time_ns()
        self._task_span(task.task_id)
        steps = {
            "validate": self._validate,
            "pull_request": self._pull_request,
            "ci": self._ci,
            "sync": self._sync,
            "merge": self._merge,
        }
        try:
            if node.kind != "validate" and self.forge is None:
                raise RuntimeError(f"{node.kind} のノードには GitHub（forge）が要る")
            steps[node.kind](task, node_index, started)
        except MergeRefusedError as exc:
            log.info("%s：マージの関門が断った（%s）", task.task_id, exc)
            self._run_span(
                task.task_id,
                f"merge {task.task_id}",
                started,
                False,
                {"error": str(exc)},
                [("merge", "fail", str(exc))],
            )
            self._failed(task, node_index, "merge", str(exc))
        except Exception as exc:
            log.exception("%s の %s で失敗した", task.task_id, node.kind)
            self._run_span(task.task_id, f"{node.kind} {task.task_id}", started, False, {"error": str(exc)})
            decision = self._failed(task, node_index, "github", f"{type(exc).__name__}: {exc}", infra=True)
            if decision.action == "retry":
                self.store.set_progress(task.task_id, replace(decision.progress, poll_at=time.time() + self.poll_s))

    def _validate(self, task: TaskSpec, node_index: int, started: int) -> None:
        node = task.nodes[node_index]
        assert node.check is not None
        assert node.path is not None
        worktree = self._worktree(task)
        problems = validate(node.check, worktree, node.path)
        if node.check == "profile_choice" and not problems:
            # 選んだ型を置く（M20 #239）。土台役はこれを土台にする。コミットは土台役の分と一緒に入る
            choice = ProfileChoice.model_validate_json((worktree / node.path).read_text(encoding="utf-8"))
            if choice.profile:  # 空は型の前に作ったプロダクト（検査が通したもの）
                materialize(PROFILES_DIR, choice.profile, worktree)
        self._run_span(
            task.task_id,
            f"validate {task.task_id}",
            started,
            not problems,
            {"check": node.check},
            [(node.check, "fail" if problems else "pass", "\n".join(problems)[:2000] or None)],
        )
        if problems:
            self._failed(task, node_index, "validate", "設計物の形の検査で落ちた。\n" + "\n".join(problems))
        else:
            self._passed(task.task_id, self.store.progress(task.task_id))

    def _pull_request(self, task: TaskSpec, node_index: int, started: int) -> None:
        assert self.forge is not None
        progress = self.store.progress(task.task_id)
        worktree = self._worktree(task)
        title = f"{task.task_id} {task.title}".strip()
        issue = progress.issue_number or self.forge.ensure_issue(title, f"Buildia のタスク {task.task_id}。")
        base = self._stack_branch(task) or self.base
        body = pr_body(task.task_id, task.title, issue, self._docs_note(task, task.nodes[node_index], worktree, base))
        if progress.pr_number:
            # 前の試行の PR がある：push の前に本文を直す（CI の pull_request の出来事が、新しい本文を持つように）
            self.forge.set_pr_body(progress.pr_number, body)
        sha = self.forge.push(worktree, task.branch())
        pr = self.forge.ensure_pr(task.branch(), f"{task.branch_type}: {title}", body, base=base)
        updated = replace(progress, issue_number=issue, pr_number=pr, head_sha=sha, poll_at=None, pr_base=base)
        self.store.set_progress(task.task_id, updated)
        self._run_span(task.task_id, f"pr {task.task_id}", started, True, {"pr": pr, "sha": sha})
        self._passed(task.task_id, self.store.progress(task.task_id))

    def _ci(self, task: TaskSpec, node_index: int, started: int) -> None:
        assert self.forge is not None
        progress = self.store.progress(task.task_id)
        # CI を待った時間は、このコミットで最初に CI を見たときから数える（結果が出たら消す）
        progress = replace(progress, ci_since=progress.ci_since or started / 1e9)
        assert progress.head_sha
        state, ci_log = self.forge.ci_status(progress.head_sha)
        now = time.time()
        if state == "missing":
            since = progress.ci_missing_since or now
            if now - since <= self.ci_start_timeout_s:
                self.store.set_progress(
                    task.task_id, replace(progress, ci_missing_since=since, poll_at=now + self.poll_s)
                )
                return
            # 待ち続けない。中身は変えない（フィンガープリントを同じにして、2 回続けば人の確認待ちにする）
            self._ci_done(task.task_id, progress, "missing", now)
            self.store.set_progress(task.task_id, replace(progress, ci_missing_since=None, poll_at=None, ci_since=None))
            self._run_span(
                task.task_id,
                f"ci {task.task_id}",
                started,
                False,
                {"sha": progress.head_sha},
                [("ci", "fail", "missing")],
            )
            self._failed(task, node_index, "ci_missing", CI_MISSING)
            return
        if state == "pending":
            self.store.set_progress(task.task_id, replace(progress, ci_missing_since=None, poll_at=now + self.poll_s))
            return
        green = progress.head_sha if state == "success" else progress.ci_green_sha
        self._ci_done(task.task_id, progress, state, now)
        self.store.set_progress(
            task.task_id, replace(progress, ci_missing_since=None, poll_at=None, ci_green_sha=green, ci_since=None)
        )
        self._run_span(
            task.task_id,
            f"ci {task.task_id}",
            started,
            state == "success",
            {"sha": progress.head_sha},
            [("ci", "pass" if state == "success" else "fail", state)],
        )
        if state == "success":
            self._passed(task.task_id, self.store.progress(task.task_id))
        else:
            self._failed(task, node_index, "ci", ci_log)

    def _ci_done(self, task_id: str, progress: Progress, result: str, now: float) -> None:
        assert progress.ci_since is not None
        self.telemetry.ci_waited(max(0.0, now - progress.ci_since), result, self._stamp(task_id=task_id))

    def _sync(self, task: TaskSpec, node_index: int, started: int) -> None:
        """積む先がマージされるのを待ち、main を取り込む（基本設計書 10.2 節、#17）。"""
        assert self.forge is not None
        progress = self.store.progress(task.task_id)
        if task.stack_on and self.store.task_state(task.stack_on).status != "done":
            self.store.set_progress(task.task_id, replace(progress, poll_at=time.time() + self.poll_s))
            return
        worktree = self._worktree(task)
        self.forge.fetch(self.repo)
        state, conflicts = git.merge(worktree, f"origin/{self.base}")
        self._run_span(task.task_id, f"sync {task.task_id}", started, state != "conflict", {"result": state})
        if state == "conflict":
            # 印を残したままコミットする。解消役は、コンフリクトしたファイルだけを直す（範囲の検査がそのまま使える）
            git.commit_all(worktree, f"chore(buildia): {task.task_id} main を取り込む（コンフリクトあり）")
            self.store.set_progress(task.task_id, replace(progress, conflicts=conflicts, poll_at=None))
            log.info("%s：main を取り込んだらコンフリクトした（%s）", task.task_id, ", ".join(conflicts))
        elif state == "merged" or progress.pr_base != self.base:
            self._push_synced(task, node_index, replace(progress, poll_at=None))
        else:
            self._passed(task.task_id, replace(progress, poll_at=None))

    def _merge(self, task: TaskSpec, node_index: int, started: int) -> None:
        assert self.forge is not None
        progress = self.store.progress(task.task_id)
        assert progress.pr_number
        assert progress.head_sha
        self.forge.merge(progress.pr_number, progress.head_sha)
        if progress.issue_number:
            self.forge.close_issue(
                progress.issue_number, f"PR #{progress.pr_number} を main にマージした（{progress.head_sha[:7]}）。"
            )
        if task.supersedes is not None:
            self.forge.close_pr(
                task.supersedes,
                f"Buildia：{task.task_id}（PR #{progress.pr_number}）で、この更新を取り込んだ。",
            )
        self._run_span(
            task.task_id, f"merge {task.task_id}", started, True, {"pr": progress.pr_number}, [("merge", "pass", None)]
        )
        self.telemetry.merged_after(progress.attempt, self._stamp(task_id=task.task_id))
        self._fix_lead_time(task, progress)
        # SLO「CI が通っていないコミットをマージしない」。マージしたコミットで CI が通っていたか
        self._event(TASK_MERGED, {MERGE_CI_GREEN: progress.ci_green_sha == progress.head_sha}, task.task_id)
        self._deliver_main(progress.issue_number)
        self._passed(task.task_id, self.store.progress(task.task_id))

    def _deliver_main(self, issue: int | None) -> None:
        """マージしたら、main の最新を配達する（M23 #253、基本設計書 11.10）。

        型に配達の項目があるプロダクトだけ。失敗してもタスクは戻さない（マージは済んでいる）。結果は Issue に書く。
        """
        if self.deliverer is None or self.forge is None:
            return
        self.forge.fetch(self.repo)
        commit = git.rev_parse(self.repo, f"origin/{self.base}")
        raw = git.show_file(self.repo, commit, PROJECT_FILE)
        try:
            project = ProjectInfo.model_validate_json(raw) if raw is not None else None
            profile = load_profile(PROFILES_DIR, project.profile) if project and project.profile else None
        except (ValidationError, ProfileError):
            return
        if profile is None or profile.deploy is None:
            return  # 型の無いプロダクト・配達の項目の無い型は配達しない
        source = self.home / "delivery" / commit[:12]
        git.add_detached(self.repo, source, commit)
        try:
            delivered = self.deliverer.deliver(self.product, source, profile.deploy, commit)
            note = f"main（{commit[:7]}）を配達した：{delivered.url}\n鍵は Buildia の画面か API で見られる。"
        except DeliveryError as error:
            log.warning("配達できなかった：%s", error)
            note = f"main（{commit[:7]}）を配達できなかった。\n\n```\n{str(error)[-2000:]}\n```"
        finally:
            git.remove_worktree(self.repo, source)
        if issue:
            self.forge.comment(issue, note)

    def _fix_lead_time(self, task: TaskSpec, progress: Progress) -> None:
        """直し（改善項目）をマージした：入口の Issue を作ってからの時間を送る。入口の Issue が無いタスクは送らない。"""
        if progress.issue_opened_at is None or progress.issue_number is None:
            return
        row = self.store.improvement(progress.issue_number)
        if row is None or row.verdict != "new" or row.task_id != task.task_id:
            return
        seconds = max(0.0, time.time() - progress.issue_opened_at)
        self.telemetry.issue_lead_time(seconds, "fix", self._stamp(task_id=task.task_id))

    def _memory_ok(self) -> bool:
        """VM の空きメモリが、次のコンテナに足りるか（基本設計書 8.2 節）。測れなければ、足りるとみなす。"""
        if self.memory_probe is None:
            return True
        free = self.memory_probe()
        if free is not None and free < self.min_free_mb:
            log.info("VM の空きメモリが %.0f MB（%.0f MB 要る）。次のコンテナを待たせる", free, self.min_free_mb)
            return False
        return True

    def _disk_ok(self) -> bool:
        """ディスクの空きが足りるか（11.5 節）。測るのは disk_check_s に 1 回まで。測れなければ足りるとみなす。"""
        if self.disk_probe is None:
            return True
        now = time.time()
        if self._disk is None or now - self._disk[0] >= self.disk_check_s:
            reading = self.disk_probe()
            for location, free in reading.free_mb().items():
                self.telemetry.disk_free(location, free, self._stamp())
            self._disk = (now, reading.problem())
            if self._disk[1]:
                log.warning("%s。次のコンテナを待たせる", self._disk[1])
        return self._disk[1] is None

    def _launch_or_wait(
        self,
        task_id: str,
        running: dict[Future[RunRecord], Launched],
        pool: ThreadPoolExecutor,
        blocked_until: float | None,
        memory_ok: Callable[[], bool],
        disk_ok: Callable[[], bool] = lambda: True,
    ) -> float | None:
        """コンテナを使うノードを起こす。起こせないなら、いつ見直すかを返す（枠が空くのを待つときは None）。"""
        if blocked_until is not None:
            return blocked_until
        if len(running) >= self.max_parallel:
            return None
        if not disk_ok():
            return time.time() + self.disk_wait_s
        if not memory_ok():
            return time.time() + self.memory_wait_s
        if self.slots is not None and not self.slots.acquire(blocking=False):
            return time.time() + SLOT_WAIT_S  # ほかのプロダクトが枠を使っている
        try:
            launched = self._launch(task_id)
        except BaseException:
            if self.slots is not None:
                self.slots.release()
            raise
        running[pool.submit(self._run_in_slot, launched)] = launched
        return None

    def _run_in_slot(self, launched: Launched) -> RunRecord:
        try:
            return self._run(launched)
        finally:
            if self.slots is not None:
                self.slots.release()

    # ループ

    def _step(self, running: dict[Future[RunRecord], Launched], pool: ThreadPoolExecutor) -> tuple[bool, list[float]]:
        """動かせるノードを 1 周動かす。コンテナを使わないノードを進めたか、次に見直す時刻の一覧を返す。"""
        now = time.time()
        until = self.store.blocked_until()
        if until is not None and until <= now:
            self.store.set_blocked_until(None, None)
            until = None
        wake: list[float] = []
        progressed = False
        memory_ok = functools.cache(self._memory_ok)  # 1 周に 1 回だけ測る
        disk_ok = functools.cache(self._disk_ok)
        for task_id in [] if self.stop.is_set() else ready(self.store.tasks(), capacity=10**6):
            task = self.store.task_spec(task_id)
            index = self.store.task_state(task_id).next_node
            node = task.nodes[index]
            resolving = node.kind == "sync" and bool(self.store.progress(task_id).conflicts)
            if node.kind in SLOT_KINDS or resolving:
                if (at := self._launch_or_wait(task_id, running, pool, until, memory_ok, disk_ok)) is not None:
                    wake.append(at)
                continue
            poll_at = self.store.progress(task_id).poll_at
            if poll_at is not None and poll_at > now:
                wake.append(poll_at)
                continue
            self._program(task, index)
            progressed = True
        return progressed, wake

    def run(self, forever: bool = False) -> None:
        """動かせるタスクが無くなるまで動かす。

        forever（常駐、#21）なら、終わっても止まらず、home/inbox の計画を拾い続ける。待つのは idle_s ずつにして、
        新しい計画と stop にすぐ気づく。stop が立ったら、動いている実行を待ってから終わる。
        """
        pool = ThreadPoolExecutor(max_workers=self.max_parallel, thread_name_prefix=f"{self.name}-run")
        with keep_awake(), pool:
            self._recover()
            self._open_spans()
            running: dict[Future[RunRecord], Launched] = {}

            def settle(timeout: float | None) -> None:
                done, _ = wait(running, timeout=timeout, return_when=FIRST_COMPLETED)
                for future in done:
                    self._settle(running.pop(future), future)

            while True:
                if self.stop.is_set() and not running:
                    break
                if forever and not self.stop.is_set():
                    take_inbox(self.home, self.store)
                if not self.stop.is_set():
                    self._take_interviews()
                if forever and not self.stop.is_set():
                    self.take_signals()
                progressed, wake = self._step(running, pool)
                if progressed:
                    continue
                if forever:
                    wake.append(time.time() + self.idle_s)
                if running:
                    settle(max(0.0, min(wake) - time.time()) if wake else None)
                elif wake:
                    self.sleep(max(0.0, min(wake) - time.time()))
                else:
                    break
            self._close_spans()
