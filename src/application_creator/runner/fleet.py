"""複数のプロダクトをまとめて動かす（fleet。M8、基本設計書 8.2・8.3 節、D7）。

- 登録したプロダクト（<root>/products/<名前>/product.json）ごとに、ランナーを 1 つのスレッドで常駐させる
- コンテナの枠は、全部のランナーで分け合う（全体で max_parallel。8GB の Mac で上限を守るため）
- 新しいプロダクトの依頼（<root>/inbox/products/）を受け取り、GitHub にリポジトリを作って登録する。作れなければ
  理由を書いて inbox/products/bad/ に移し、半端な置き場所は消す（同じ名前でやり直せるように）
- 生きている印は <root>/fleet.json。サーバーはこれが古ければ起こし直す。root ごとに 1 つだけ動く（ロック）
"""

import logging
import os
import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from application_creator.adapters import products
from application_creator.core.plan import Plan
from application_creator.core.products import ProductInfo, ProductRequest
from application_creator.core.telemetry import (
    FLEET_HEARTBEAT,
    FLEET_SLEPT,
    FLEET_STOPPED,
    NULL_TELEMETRY,
    SERVICE_COMMIT_TIME,
    SERVICE_STARTED,
    SLEPT_FROM,
    TelemetrySink,
    VersionStamp,
    format_traceparent,
    parse_traceparent,
)
from application_creator.core.trace import Span, new_span_id, new_trace_id
from application_creator.roles import ADOPTION_ID, adoption_task

log = logging.getLogger("application_creator.runner")

BEAT_EVERY_S = 30.0  # SLO の「fleet が止まらない」は 1 分ごとに数えるので、その半分
SLEPT_GAP_S = 120.0  # 同じプロセスで、1 周のあいだにこれより時間が飛んだら、Mac が眠っていたとみなす
SLO_EVERY_S = 300.0


class ProductRunner(Protocol):
    stop: threading.Event

    def run(self, forever: bool = False) -> None: ...


MakeRunner = Callable[[ProductInfo, threading.BoundedSemaphore], ProductRunner]
CreateRepo = Callable[[ProductRequest, Path], str]
AdoptRepo = Callable[[ProductRequest, Path], tuple[str, str]]  # clone して、URL と既定のブランチを返す


def _no_adopt(request: ProductRequest, repo: Path) -> tuple[str, str]:
    raise RuntimeError("このランナーは、既存のリポジトリを取り込めない（--github が要る）")


class Fleet:
    def __init__(  # noqa: PLR0913 観測と SLO の口が増えた。どれも名前で渡す
        self,
        root: Path,
        *,
        make_runner: MakeRunner,
        create_repo: CreateRepo,
        adopt_repo: AdoptRepo = _no_adopt,
        max_parallel: int = 2,
        idle_s: float = 5.0,
        now: Callable[[], float] = time.time,
        telemetry: TelemetrySink = NULL_TELEMETRY,
        commit_time: float | None = None,
        slo_check: Callable[[], object] | None = None,
        slo_every_s: float = SLO_EVERY_S,
    ) -> None:
        self.root = root
        self.telemetry = telemetry
        self.commit_time = commit_time
        self.slo_check = slo_check
        self.slo_every_s = slo_every_s
        self._beat_at: float | None = None
        self._step_at: float | None = None
        self._slo_at: float | None = None
        self.make_runner = make_runner
        self.create_repo = create_repo
        self.adopt_repo = adopt_repo
        self.slots = threading.BoundedSemaphore(max_parallel)
        self.idle_s = idle_s
        self.now = now
        self.stop = threading.Event()
        self.runners: dict[str, tuple[ProductRunner, threading.Thread]] = {}

    def _take_requests(self) -> None:
        for path, request in products.pending(self.root):
            folder = products.product_dir(self.root, request.name)
            if folder.exists():
                products.set_aside(path, f"{request.name} はもう登録されている")
                continue
            repo = products.repo_of(self.root, request.name)
            span = self._request_span(request)
            try:
                if request.adopt is not None:
                    url, base = self.adopt_repo(request, repo)
                else:
                    url, base = self.create_repo(request, repo), "main"
            except Exception as exc:
                log.exception("プロダクト %s のリポジトリを用意できなかった", request.name)
                shutil.rmtree(folder, ignore_errors=True)
                verb = "取り込め" if request.adopt is not None else "作れ"
                products.set_aside(path, f"リポジトリを{verb}なかった：{exc}")
                self._end_request(request, span, ok=False, error=str(exc))
                continue
            adopted = request.adopt is not None
            info = ProductInfo(
                name=request.name,
                title=request.title,
                repo_url=url,
                created_at=self.now(),
                base=base,
                adopted=adopted,
                dependabot=not adopted,  # 取り込んだものは既定で扱わない（11.3 節）
            )
            products.register(self.root, info)
            if adopted:
                plan = Plan(
                    plan_id=ADOPTION_ID,
                    tasks=[adoption_task(request.title)],
                    traceparent=format_traceparent(span.trace_id, span.span_id),  # 取り込みの仕事も同じトレースに
                )
                products.queue_plan(self.root, request.name, plan)
            self._end_request(request, span, ok=True)
            products.done(path)
            log.info("プロダクト %s を登録した（%s%s）", request.name, url, "、取り込み" if adopted else "")

    def _request_span(self, request: ProductRequest) -> Span:
        """依頼 1 つのスパン。サーバーの操作のスパン（依頼の traceparent）の子にする。"""
        parent = parse_traceparent(request.traceparent) if request.traceparent else None
        return Span(
            trace_id=parent[0] if parent else new_trace_id(),
            span_id=new_span_id(),
            parent_span_id=parent[1] if parent else None,
            name="product adopt" if request.adopt is not None else "product create",
            start_ns=time.time_ns(),
        )

    def _end_request(self, request: ProductRequest, span: Span, *, ok: bool, error: str | None = None) -> None:
        ended = span.model_copy(
            update={
                "end_ns": time.time_ns(),
                "status": "ok" if ok else "error",
                "attributes": {"error": error} if error else {},
            }
        )
        try:
            self.telemetry.span(ended, VersionStamp(product=request.name))
        except Exception:  # 観測が落ちても、仕事は止めない
            log.exception("観測にスパンを送れなかった（%s）", span.name)

    def _start(self, info: ProductInfo) -> None:
        runner = self.make_runner(info, self.slots)

        def run() -> None:
            try:
                runner.run(forever=True)
            except Exception:
                log.exception("プロダクト %s のランナーが落ちた。次の回に起こし直す", info.name)

        thread = threading.Thread(target=run, name=f"p:{info.name}", daemon=True)
        self.runners[info.name] = (runner, thread)
        thread.start()
        log.info("プロダクト %s のランナーを起こした", info.name)

    def _event(self, name: str, attributes: dict[str, str | int | float | bool] | None = None) -> None:
        try:
            self.telemetry.event(name, attributes or {})
        except Exception:  # 観測が落ちても、仕事は止めない
            log.exception("観測に出来事を送れなかった（%s）", name)

    def _observe(self) -> None:
        """SLO の生きている印を送り、ときどき SLO を計算して知らせを書く（docs/slo.md）。"""
        now = self.now()
        if self._step_at is not None and now - self._step_at > SLEPT_GAP_S + self.idle_s:
            # プロセスは生きたまま時間が飛んだ：Mac が眠っていた（要件で受け入れている止まり。数えない）
            self._event(FLEET_SLEPT, {SLEPT_FROM: self._step_at})
        self._step_at = now
        if self._beat_at is None or now - self._beat_at >= BEAT_EVERY_S:
            self._beat_at = now
            self._event(FLEET_HEARTBEAT)
        if self.slo_check is not None and (self._slo_at is None or now - self._slo_at >= self.slo_every_s):
            self._slo_at = now
            try:
                self.slo_check()
            except Exception:
                log.exception("SLO を計算できなかった。次の回にまた計算する")

    def step(self) -> None:
        products.set_fleet_heartbeat(self.root, self.now(), os.getpid())
        self._observe()
        self._take_requests()
        for info in products.listed(self.root):
            current = self.runners.get(info.name)
            if products.paused(self.root, info.name) is not None:
                if current is not None and not current[0].stop.is_set():
                    current[0].stop.set()  # 止めるスイッチ（11.5 節）。動いている実行は、終わるまで待ってから止まる
                    log.info("プロダクト %s を止めた（止めるスイッチ）", info.name)
                continue
            if current is None or not current[1].is_alive():
                self._start(info)

    def run(self) -> None:
        if self.commit_time is not None:  # 「main にマージしてから 24 時間以内に新しいコードで動く」の元
            self._event(SERVICE_STARTED, {SERVICE_COMMIT_TIME: self.commit_time})
        while not self.stop.is_set():
            try:
                self.step()
            except Exception:
                log.exception("fleet の 1 周で失敗した。続ける")
            self.stop.wait(self.idle_s)
        self.shutdown()

    def shutdown(self) -> None:
        self._event(FLEET_STOPPED)  # 決まった止め方。ここから次に起きるまでは、止まっていても数えない
        for runner, _ in self.runners.values():
            runner.stop.set()
        for _, thread in self.runners.values():
            thread.join(timeout=60)
