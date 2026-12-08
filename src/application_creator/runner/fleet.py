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
from application_creator.core.products import ProductInfo, ProductRequest

log = logging.getLogger("application_creator.runner")


class ProductRunner(Protocol):
    stop: threading.Event

    def run(self, forever: bool = False) -> None: ...


MakeRunner = Callable[[ProductInfo, threading.BoundedSemaphore], ProductRunner]
CreateRepo = Callable[[ProductRequest, Path], str]


class Fleet:
    def __init__(
        self,
        root: Path,
        make_runner: MakeRunner,
        create_repo: CreateRepo,
        max_parallel: int = 2,
        idle_s: float = 5.0,
        now: Callable[[], float] = time.time,
    ) -> None:
        self.root = root
        self.make_runner = make_runner
        self.create_repo = create_repo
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
            try:
                url = self.create_repo(request, products.repo_of(self.root, request.name))
            except Exception as exc:
                log.exception("新しいプロダクト %s のリポジトリを作れなかった", request.name)
                shutil.rmtree(folder, ignore_errors=True)
                products.set_aside(path, f"リポジトリを作れなかった：{exc}")
                continue
            info = ProductInfo(name=request.name, title=request.title, repo_url=url, created_at=self.now())
            products.register(self.root, info)
            products.done(path)
            log.info("新しいプロダクト %s を登録した（%s）", request.name, url)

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

    def step(self) -> None:
        products.set_fleet_heartbeat(self.root, self.now(), os.getpid())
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
        while not self.stop.is_set():
            try:
                self.step()
            except Exception:
                log.exception("fleet の 1 周で失敗した。続ける")
            self.stop.wait(self.idle_s)
        self.shutdown()

    def shutdown(self) -> None:
        for runner, _ in self.runners.values():
            runner.stop.set()
        for _, thread in self.runners.values():
            thread.join(timeout=60)
