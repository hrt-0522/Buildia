"""コンテナの中の起動プログラム：python -m baton.agent

/baton/input/run.json を読み、1 つの役の 1 つのタスクだけを行い、/baton/output に結果と記録を残す。
合否は決めない（ランナーが差分と CI で決める）。
"""

import json
import sys
from pathlib import Path
from typing import Any

from baton.agent.fake import run_fake
from baton.core import layout
from baton.core.models import AgentResult, RunSpec


class Recorder:
    """メッセージを 1 行ずつ JSONL に残す。"""

    def __init__(self, path: Path) -> None:
        self.path = path

    def __call__(self, record: dict[str, Any]) -> None:
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def run(spec: RunSpec, workdir: Path, output: Path) -> AgentResult:
    record = Recorder(output / layout.MESSAGES_FILE)
    record({"type": "start", "run_id": spec.run_id, "task_id": spec.task_id, "role": spec.role.name})
    if spec.fake_script is not None:
        outcomes = run_fake(spec.fake_script, workdir)
        for i, (action, outcome) in enumerate(zip(spec.fake_script, outcomes, strict=True)):
            record({"type": "fake_action", "index": i, "action": action.model_dump(), "outcome": outcome.model_dump()})
        return AgentResult(run_id=spec.run_id, status="completed", summary="作り物の役", outcomes=outcomes)

    # Agent SDK は本物の役のイメージにだけ入っている（作り物の役のイメージには無い）ので、ここで読み込む
    from baton.agent.claude import run_claude  # noqa: PLC0415

    return run_claude(spec, workdir, record)


def main() -> int:
    output = Path(layout.OUTPUT)
    spec = RunSpec.model_validate_json((Path(layout.INPUT) / layout.RUN_FILE).read_text(encoding="utf-8"))
    try:
        result = run(spec, Path(layout.WORK), output)
    except Exception as exc:  # 何が起きても結果を残して終わる（合否はランナーが決める）
        result = AgentResult(run_id=spec.run_id, status="error", summary=f"{type(exc).__name__}: {exc}")
    (output / layout.RESULT_FILE).write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return 0 if result.status == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
