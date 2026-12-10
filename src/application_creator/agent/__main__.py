"""コンテナの中の起動プログラム：python -m application_creator.agent

/application-creator/input/run.json を読み、1 つの役の 1 つのタスクだけを行い、
/application-creator/output に結果と記録を残す。
合否は決めない（ランナーが差分と CI で決める）。
"""

import json
import os
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

from application_creator.agent.fake import run_fake
from application_creator.core import layout
from application_creator.core.models import AgentResult, RunSpec


class Recorder:
    """メッセージを 1 行ずつ JSONL に残す。"""

    def __init__(self, path: Path) -> None:
        self.path = path

    def __call__(self, record: dict[str, Any]) -> None:
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def run(spec: RunSpec, workdir: Path, output: Path) -> AgentResult:
    if spec.aws:
        from application_creator.agent.emulator import running  # noqa: PLC0415 - AWS を使うタスクのときだけ

        with running() as env:
            os.environ.update(env)  # 役（Claude Code）や、役が動かすコマンドが受け継ぐ
            return _run(spec, workdir, output)
    return _run(spec, workdir, output)


def _run(spec: RunSpec, workdir: Path, output: Path) -> AgentResult:
    if spec.traceparent:
        os.environ["TRACEPARENT"] = spec.traceparent  # Claude Code のトレースを、ランナーの実行のスパンの子にする
    # Claude Code の記録に、どのタスクのどの試行かの印を付ける（観測の約束 1）
    stamp = {
        "app_creator.task.id": spec.task_id,
        "app_creator.attempt": str(spec.attempt),
        "app_creator.node": spec.node,
    }
    os.environ["OTEL_RESOURCE_ATTRIBUTES"] = ",".join(f"{k}={quote(v, safe='')}" for k, v in stamp.items() if v)
    record = Recorder(output / layout.MESSAGES_FILE)
    record({"type": "start", "run_id": spec.run_id, "task_id": spec.task_id, "role": spec.role.name})
    if spec.fake_script is not None:
        fake = run_fake(spec.fake_script, workdir, spec.attempt)
        for i, (action, outcome) in enumerate(zip(spec.fake_script, fake.outcomes, strict=False)):
            record({"type": "fake_action", "index": i, "action": action.model_dump(), "outcome": outcome.model_dump()})
        if fake.rate_limited:
            resets_at = time.time() + fake.resets_in_s if fake.resets_in_s is not None else None
            record({"type": "rate_limit", "status": "rejected", "resets_at": resets_at})
            return AgentResult(
                run_id=spec.run_id,
                status="rate_limited",
                summary="作り物の役（利用枠の上限）",
                outcomes=fake.outcomes,
                resets_at=resets_at,
            )
        return AgentResult(
            run_id=spec.run_id,
            status="completed",
            summary="作り物の役",
            outcomes=fake.outcomes,
            structured=fake.structured,
        )

    # Agent SDK は本物の役のイメージにだけ入っている（作り物の役のイメージには無い）ので、ここで読み込む
    from application_creator.agent.claude import run_claude  # noqa: PLC0415

    return run_claude(spec, workdir, record)


def memory_peak_mb(cgroup: Path = Path("/sys/fs/cgroup")) -> float | None:
    """このコンテナのメモリの最大（cgroup v2 は memory.peak、v1 は memory/memory.max_usage_in_bytes）。"""
    for name in ("memory.peak", "memory.max_usage_in_bytes", "memory/memory.max_usage_in_bytes"):
        path = cgroup / name
        try:
            return round(int(path.read_text().strip()) / 1024 / 1024, 1)
        except (OSError, ValueError):
            continue
    return None


def main() -> int:
    output = Path(layout.OUTPUT)
    spec = RunSpec.model_validate_json((Path(layout.INPUT) / layout.RUN_FILE).read_text(encoding="utf-8"))
    try:
        result = run(spec, Path(layout.WORK), output)
    except Exception as exc:  # 何が起きても結果を残して終わる（合否はランナーが決める）
        result = AgentResult(run_id=spec.run_id, status="error", summary=f"{type(exc).__name__}: {exc}")
    result = result.model_copy(update={"memory_peak_mb": memory_peak_mb()})
    (output / layout.RESULT_FILE).write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return 0 if result.status == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
