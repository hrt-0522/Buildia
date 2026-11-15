"""ランナーのループ：計画のタスクを、依存の順に、同時に max_parallel 個まで動かす。推論はしない。

- 状態はノードの切れ目ごとに SQLite に書く。落ちても、起こし直せば続きから動く（基本設計書 8.3 節）
- 中断した実行は途中から再開しない。作業ツリーを最後のコミットに戻し、そのノードを最初からやり直す
- 利用枠の上限の返事が来たら、新しい実行を起こすのを止め、戻る時刻まで待つ。時刻が分からなければ、間隔をのばして待つ
- 失敗したタスクに依存するタスクは動かさない。依存しないタスクは進め続ける
"""

import logging
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path

from baton.adapters import git
from baton.adapters.power import keep_awake
from baton.adapters.state import StateStore
from baton.core.models import RunRecord, RunSpec
from baton.core.schedule import backoff_s, ready
from baton.core.trace import Span, new_span_id
from baton.runner.executors import Cleanable, Executor

log = logging.getLogger("baton.runner")


@dataclass(frozen=True)
class Launched:
    task_id: str
    run_id: str
    spec: RunSpec
    worktree: Path
    started_ns: int


def _ns(seconds: float) -> int:
    return int(seconds * 1e9)


class Runner:
    def __init__(
        self,
        store: StateStore,
        repo: Path,
        home: Path,
        executor: Executor,
        max_parallel: int = 2,
        base: str = "main",
        backoff: Callable[[int], float] = backoff_s,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.store = store
        self.repo = repo
        self.home = home
        self.executor = executor
        self.max_parallel = max_parallel
        self.base = base
        self.backoff = backoff
        self.sleep = sleep

    # 準備

    def _worktree(self, task_id: str) -> Path:
        path = self.home / "work" / task_id
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            git.add_worktree(self.repo, path, branch=f"feature/{task_id}", base=self.base)
        return path

    def _recover(self) -> None:
        # 落ちたランナーのコンテナは動き続けている。作業ツリーを戻す前に止めて消す（戻したあとに書かれないように）
        if (interrupted := self.store.running_run_ids()) and isinstance(self.executor, Cleanable):
            self.executor.cleanup(interrupted)
        for task_id in self.store.recover():
            worktree = self.home / "work" / task_id
            if worktree.exists():
                git.discard_changes(worktree)
            log.info("中断していた %s を、最後のノードの切れ目から動かし直す", task_id)

    def _open_spans(self) -> None:
        for plan_id, trace_id, span_id in self.store.plans():
            span = self.store.span(span_id)
            if span is None:
                self.store.put_span(
                    Span(
                        trace_id=trace_id,
                        span_id=span_id,
                        parent_span_id=None,
                        name=f"plan {plan_id}",
                        start_ns=time.time_ns(),
                    )
                )
            elif span.end_ns is not None:
                self.store.put_span(span.model_copy(update={"end_ns": None, "status": "unset"}))

    def _close_spans(self) -> None:
        """動かせるものが無くなったら、計画のスパンを閉じる。すべて終わっていれば ok、残りがあれば error。"""
        statuses = {t.status for t in self.store.tasks()}
        status = "ok" if statuses <= {"done"} else "error"
        for _, _, span_id in self.store.plans():
            span = self.store.span(span_id)
            if span is not None and span.end_ns is None:
                self.store.put_span(span.model_copy(update={"end_ns": time.time_ns(), "status": status}))

    # 動かす

    def _launch(self, task_id: str) -> Launched:
        state = self.store.task_state(task_id)
        node = self.store.task_spec(task_id).nodes[state.next_node]
        worktree = self._worktree(task_id)
        trace_id, plan_span, task_span = self.store.plan_trace(task_id)
        if self.store.span(task_span) is None:
            self.store.put_span(
                Span(
                    trace_id=trace_id,
                    span_id=task_span,
                    parent_span_id=plan_span,
                    name=f"task {task_id}",
                    start_ns=time.time_ns(),
                )
            )
        run_id = self.store.start_run(task_id, state.next_node, node.name)
        spec = RunSpec(
            run_id=run_id,
            task_id=task_id,
            role=node.role,
            prompt=node.prompt,
            fake_script=node.fake_script,
            node=node.name,
            attempt=self.store.attempt_of(run_id),
        )
        log.info("%s を起こす（%s）", run_id, node.role.name)
        return Launched(task_id, run_id, spec, worktree, time.time_ns())

    def _run(self, launched: Launched) -> RunRecord:
        return self.executor(launched.spec, launched.worktree, self.home / "runs" / launched.run_id)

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
        try:
            record = future.result()
        except Exception as exc:
            log.exception("%s の実行でランナーの側が失敗した", launched.run_id)
            record = self._crashed(launched, exc)
        self.store.finish_run(launched.run_id, record)
        trace_id, _, task_span = self.store.plan_trace(launched.task_id)
        attrs: dict[str, str | int | float | bool] = {
            "verdict": record.verdict,
            "role": record.role,
            "node": launched.spec.node,
            "attempt": launched.spec.attempt,
            "duration_s": record.duration_s,
        }
        if record.usage:
            attrs |= {f"tokens.{k}": v for k, v in record.usage.model_dump().items()}
        self.store.put_span(
            Span(
                trace_id=trace_id,
                span_id=new_span_id(),
                parent_span_id=task_span,
                name=f"run {launched.run_id}",
                start_ns=launched.started_ns,
                end_ns=time.time_ns(),
                status="ok" if record.verdict == "passed" else "error",
                attributes=attrs,
            )
        )
        log.info("%s：%s", launched.run_id, record.verdict)

        if record.verdict == "passed":
            git.commit_all(launched.worktree, f"chore(baton): {launched.task_id} {launched.spec.node}")
            self.store.set_unknown_reset_count(0)
            if self.store.advance(launched.task_id):
                self._end_task(launched.task_id, "ok")
        elif record.verdict == "rate_limited":
            if record.resets_at is not None:
                until, reason = record.resets_at, "利用枠の上限（戻る時刻つき）"
            else:
                n = self.store.unknown_reset_count()
                until, reason = time.time() + self.backoff(n), "利用枠の上限（戻る時刻が分からない）"
                self.store.set_unknown_reset_count(n + 1)
            current = self.store.blocked_until() or 0
            self.store.set_blocked_until(max(until, current), reason)
            self.store.set_task_status(launched.task_id, "pending")
            log.info("利用枠の上限。%.1f 秒待つ", max(until, current) - time.time())
        else:
            self.store.set_task_status(launched.task_id, "failed")
            self._end_task(launched.task_id, "error")

    def _end_task(self, task_id: str, status: str) -> None:
        _, _, task_span = self.store.plan_trace(task_id)
        span = self.store.span(task_span)
        if span is not None:
            self.store.put_span(span.model_copy(update={"end_ns": time.time_ns(), "status": status}))

    def run(self) -> None:
        """動かせるタスクが無くなるまで動かす。"""
        with keep_awake(), ThreadPoolExecutor(max_workers=self.max_parallel) as pool:
            self._recover()
            self._open_spans()
            running: dict[Future[RunRecord], Launched] = {}

            def settle(timeout: float | None) -> None:
                done, _ = wait(running, timeout=timeout, return_when=FIRST_COMPLETED)
                for future in done:
                    self._settle(running.pop(future), future)

            while True:
                until = self.store.blocked_until()
                if until is not None:
                    wait_s = until - time.time()
                    if wait_s > 0:
                        if running:
                            settle(wait_s)
                        else:
                            self.sleep(wait_s)
                        continue
                    self.store.set_blocked_until(None, None)
                for task_id in ready(self.store.tasks(), self.max_parallel - len(running)):
                    launched = self._launch(task_id)
                    running[pool.submit(self._run, launched)] = launched
                if not running:
                    break
                settle(None)
            self._close_spans()
