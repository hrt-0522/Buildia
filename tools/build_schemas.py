"""プログラムが検査する JSON の形（JSON Schema）を、pydantic のモデルから作る。手で直さない。

uv run python tools/build_schemas.py          # 作り直す
uv run python tools/build_schemas.py --check  # モデルとずれていたら 1 で終わる（CI 用）
"""

import json
import sys
from pathlib import Path

from pydantic import BaseModel

from buildia.core.api_changes import AcceptedBreaks
from buildia.core.cloud_task import CloudResult, CloudTask
from buildia.core.evaluation import EvalConfig, ExperimentResults, Problem, Ratings
from buildia.core.feature import ExecPlan, Findings, ImplementationReport, ProjectInfo, TaskList
from buildia.core.interview import ListenerTurn, ResearchNotes
from buildia.core.plan import Plan
from buildia.core.profiles import Profile, ProfileChoice
from buildia.core.proposals import ActiveConfig, Proposal
from buildia.pirate_puzzle import Puzzle

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS: dict[str, type[BaseModel]] = {
    "plan.schema.json": Plan,
    "tasks.schema.json": TaskList,
    "findings.schema.json": Findings,
    "exec-plan.schema.json": ExecPlan,
    "project.schema.json": ProjectInfo,
    "implementation.schema.json": ImplementationReport,
    "listener.schema.json": ListenerTurn,
    "research.schema.json": ResearchNotes,
    "eval-problem.schema.json": Problem,
    "eval-config.schema.json": EvalConfig,
    "eval-results.schema.json": ExperimentResults,
    "config-proposal.schema.json": Proposal,
    "config-active.schema.json": ActiveConfig,
    "eval-ratings.schema.json": Ratings,
    "api-breaking-changes.schema.json": AcceptedBreaks,
    "cloud-task.schema.json": CloudTask,
    "cloud-result.schema.json": CloudResult,
    "profile.schema.json": Profile,
    "profile-choice.schema.json": ProfileChoice,
    "pirate-puzzle.schema.json": Puzzle,
}


def render(model: type[BaseModel]) -> str:
    return json.dumps(model.model_json_schema(), ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str]) -> int:
    stale = []
    for name, model in SCHEMAS.items():
        path = ROOT / "schemas" / name
        text = render(model)
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            stale.append(name)
            if "--check" not in argv:
                path.write_text(text, encoding="utf-8")
    if "--check" in argv and stale:
        print(f"schemas がモデルと合っていない：{', '.join(stale)}。uv run python tools/build_schemas.py で作り直す")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
