"""海賊の1問を同じ4条件で比べる。開発専用の単独プロセスで実行する。"""

import argparse
import json
from collections.abc import Awaitable, Callable
from contextlib import ExitStack
from dataclasses import asdict, dataclass, field
from functools import partial
from time import perf_counter
from typing import Never
from unittest.mock import patch

import httpx2
from fastapi import Request, Response
from fastapi.testclient import TestClient

from buildia import pirate_puzzle, portal_api
from buildia.pirate_puzzle import Icon, Puzzle
from buildia.puzzle_composer import ICONS, Conditions, LocalComposer, Mode, Plan, compose

CASES: tuple[tuple[str, Icon, Mode | None], ...] = (
    ("星の箱を探したい", "star", None),
    ("月の箱を探したい", "moon", None),
    ("星の箱を探したい。1枚ずつめくって決めたい", "star", "flip"),
    ("月の箱を探したい。並べてタップ", "moon", "pair"),
)
MOCKS = ("mock_ok", "mock_mismatch", "mock_invalid", "mock_unavailable", "mock_timeout")


@dataclass
class Counts:
    trials: int = 0
    issued: int = 0
    failed: int = 0
    proposed: int = 0
    valid: int = 0
    accepted: int = 0
    violations: int = 0
    rejected: dict[str, int] = field(default_factory=dict)
    grading_ok: int = 0
    server_ms: float = 0.0

    def record(self, candidate: Plan | None, selected: Plan, target: Icon, mode: Mode | None, missing: str) -> None:
        reason = missing
        if candidate is not None:
            self.proposed += 1
            matches = candidate.target == target and mode in (None, candidate.mode)
            coherent = (candidate.layout == "single") == (candidate.action == "flip")
            self.valid += matches and coherent
            # ルールで同じ値になることがある。compose が返したオブジェクトで区別する。
            if selected is candidate:
                self.accepted += 1
                self.violations += not matches
                return
            reason = "inconsistent" if not coherent else "mismatch" if not matches else "other"
        self.rejected[reason] = self.rejected.get(reason, 0) + 1


def _reply(name: str, request: httpx2.Request) -> httpx2.Response:
    if name == "mock_timeout":
        raise httpx2.ReadTimeout("timeout")
    if name == "mock_unavailable":
        return httpx2.Response(503)
    conditions = json.loads(json.loads(request.content)["messages"][1]["content"])
    target = conditions["target"]
    flip = conditions["mode"] == "flip"
    if name == "mock_mismatch":
        if conditions["mode"]:
            flip = not flip
        else:
            target = "star" if target == "moon" else "moon"
    plan = dict(
        version=1,
        component="chestChoice",
        left="star",
        target=target,
        layout="single" if flip else "pair",
        action="flip" if flip else "tap",
    )
    message = {"role": "assistant", "content": "{" if name == "mock_invalid" else json.dumps(plan)}
    body = json.dumps({"choices": [{"finish_reason": "stop", "message": message}]})
    return httpx2.Response(200, headers={"content-type": "application/json"}, stream=httpx2.ByteStream(body.encode()))


def _grade(problem: Puzzle, target: Icon) -> bool:
    state = pirate_puzzle.start(problem, icons=frozenset(ICONS))
    # 同じ初期状態から別々に選び、指定の印と正誤を照合する。
    results = [
        state.select(attempt=problem.attempt, operation="check", turn=1, choice=box.id).correct is (box.icon == target)
        for box in problem.choices
    ]
    return all(results)


def measure(name: str, repeat: int) -> Counts:
    counts = Counts()
    candidate: Plan | None = None
    missing = "no_plan"

    def respond(request: httpx2.Request) -> httpx2.Response:
        nonlocal missing
        if name in ("mock_timeout", "mock_unavailable", "mock_invalid"):
            missing = name.removeprefix("mock_")
        return _reply(name, request)

    class Observed(LocalComposer):
        async def propose(self, conditions: Conditions) -> Plan | None:
            nonlocal candidate
            candidate = await super().propose(conditions)
            return candidate

    async def observe(conditions: Conditions, composer: LocalComposer | None) -> Plan:
        nonlocal candidate, missing
        candidate = None
        missing = "no_plan"
        selected = await compose(conditions, composer)
        if composer is not None:
            counts.record(candidate, selected, target, mode, missing)
        return selected

    with ExitStack() as stack:
        source = None
        if name in MOCKS:
            source = Observed(1, "mock")
            transport = httpx2.MockTransport(respond)
            stack.enter_context(patch.object(httpx2, "AsyncClient", partial(httpx2.AsyncClient, transport=transport)))
        elif name == "local" and (local := LocalComposer.configured()) is not None:
            source = Observed(local.port, local.model)
        elif name != "rule":
            raise ValueError("比較条件を確認してください")
        stack.enter_context(patch.object(LocalComposer, "configured", return_value=source))
        stack.enter_context(patch.object(portal_api, "compose", observe))
        app = portal_api.create_app()

        @app.middleware("http")
        async def timed(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
            start = perf_counter()
            try:
                return await call_next(request)
            finally:
                counts.server_ms += (perf_counter() - start) * 1000

        with TestClient(app, raise_server_exceptions=False) as client:
            for prompt, target, mode in CASES * repeat:
                counts.trials += 1
                response = client.post("/api/v1/portal/puzzles", json={"prompt": "1人で海賊の宝探しを1問。" + prompt})
                if response.status_code != 200:
                    counts.failed += 1
                    continue
                counts.issued += 1
                try:
                    issued = portal_api.Issued.model_validate_json(response.content)
                    counts.grading_ok += _grade(issued.problem, target) and mode in (None, issued.mode)
                except (TypeError, ValueError, RuntimeError):
                    continue
    counts.server_ms = round(counts.server_ms, 3)
    return counts


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        # 入力した値をエラーメッセージに転載しない。
        super().error("引数を確認してください。--repeat は1〜64回です。使い方は --help で確認できます。")


def main(argv: list[str] | None = None) -> None:
    parser = _Parser(
        description="海賊の1問のサーバー時間を比較。標準は通信なしの模擬。端末のP-16は対象外。",
        allow_abbrev=False,
        epilog="--local は BUILDIA_PUZZLE_PORT と BUILDIA_PUZZLE_MODEL が未設定なら未測定。"
        "集計は notes/puzzle-benchmark.md を参照。",
    )
    parser.add_argument("--repeat", type=int, default=5, help="4条件を繰り返す回数（1〜64、標準5）")
    parser.add_argument("--local", action="store_true", help="模擬に代えて設定済みの127.0.0.1の推論先を使う")
    args = parser.parse_args(argv)
    if not 1 <= args.repeat <= 64:
        parser.error("繰り返しは1〜64回です")
    runs = {"rule": asdict(measure("rule", args.repeat))}
    status = "未測定（模擬のみ）"
    if args.local:
        local = LocalComposer.configured()
        status = "未測定（設定なし・不正）"
        if local is not None:
            runs["local"] = asdict(measure("local", args.repeat))
            status = "実接続を試行"
    else:
        for name in MOCKS:
            runs[name] = asdict(measure(name, args.repeat))
    print(json.dumps({"local": status, "runs": runs}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
