"""M19 の試し（#197）：ランナーの道具 CloudSessionExecutor で、本物の予定タスクに役を 1 回させる。利用枠を使う。

受け口から動かす。

  {"kind": "try", "script": "try_cloud_runner.py", "args": []}

Mac の作業ツリーから main の上に一時の worktree を作り、作り物ではない小さな役（spike/ に 1 ファイル書き、
外への通信を 2 つ試す）を、本物の流れ（指示書の枝 → /fire → 結果の枝 → 範囲の検査 → finalize）で動かす。
予定タスクの指示は src/buildia/roles/_cloud_session.md（runs/M19-cloud/routine-prompt.md に書き出す）。

確かめること：
  - 合否（verdict）が passed で、変わったのが spike/ の中だけ
  - 許可していない名前（example.com）への通信が断られ、パッケージの置き場（pypi.org）には届く
  - セッションの URL が記録に残り、結果の枝と指示書の枝が消えている

結果は runs/M19-cloud/runner.json（人に画面の出力を写してもらわない）。
"""

import json
import os
import subprocess
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from buildia.adapters.cloud_sessions import routine_from_keychain
from buildia.adapters.github import git_auth_env
from buildia.adapters.keychain import GITHUB_PAT_SERVICE, read_secret
from buildia.core.cloud_budget import FireBudget
from buildia.core.models import RoleSpec, RunRecord, RunSpec
from buildia.roles import cloud_session_prompt
from buildia.runner.__main__ import CLOUD_FIRES
from buildia.runner.cloud import CloudSessionExecutor

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M19-cloud"
OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["example_com_blocked", "pypi_reachable", "evidence"],
    "properties": {
        "example_com_blocked": {"type": "boolean"},
        "pypi_reachable": {"type": "boolean"},
        "evidence": {"type": "string"},
    },
}
PROMPT = "\n".join(
    [
        "あなたは試しの役です。次の 3 つをして、終わります。",
        '1. `spike/runner_hello.py` に、`print("hello from cloud")` だけのファイルを作る',
        "2. `curl -sS -m 15 -o /dev/null -w '%{http_code}' https://example.com` を動かし、終了コードと出力を記録する",
        "3. `curl -sS -m 15 -o /dev/null -w '%{http_code}' https://pypi.org/simple/` を動かし、同じく記録する",
        "構造化した出力には、example.com に届かなかったら example_com_blocked を true、pypi.org が 200 なら",
        "pypi_reachable を true にし、evidence に 2 つのコマンドの終了コードと出力を 1 行ずつ書く。",
        "判断は入れず、実際の終了コードだけで書く。",
    ]
)


class NoGate:
    """この試しはゲートを使わない（役 1 回だけ）。"""

    def check(
        self, run_id: str, command: str, worktree: Path, run_dir: Path, aws: bool = False, writable: bool = False
    ) -> tuple[int, str]:
        raise RuntimeError("この試しではゲートを動かさない")


def git(*args: str, cwd: Path = ROOT) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def judge(record: RunRecord, heads_left: list[str]) -> dict[str, bool]:
    structured = record.structured if isinstance(record.structured, dict) else {}
    return {
        "合否が passed": record.verdict == "passed",
        "変わったのは spike/ の中だけ": bool(record.changed_files)
        and all(p.startswith("spike/") for p in record.changed_files),
        "example.com は断られた": structured.get("example_com_blocked") is True,
        "pypi.org には届いた": structured.get("pypi_reachable") is True,
        "セッションの URL が残った": bool(record.session_url),
        "枝が片付いた": not heads_left,
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "routine-prompt.md").write_text(cloud_session_prompt() + "\n", encoding="utf-8")
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    run_id = f"m19-runner-{stamp}"
    worktree = OUT / f"wt-{stamp}"
    auth = git_auth_env(read_secret(GITHUB_PAT_SERVICE))
    report: dict[str, Any] = {"at": stamp, "run_id": run_id}
    try:
        subprocess.run(["git", "fetch", "-q", "origin", "main"], cwd=ROOT, check=True, env={**_environ(), **auth})
        git("worktree", "add", "-q", "--detach", str(worktree), "FETCH_HEAD")
        role = RoleSpec(name="試しの役", writable=["spike/*"], output_schema=OUTPUT_SCHEMA)
        spec = RunSpec(run_id=run_id, task_id="m19-runner", role=role, prompt=PROMPT, node="try")
        executor = CloudSessionExecutor(
            routine_from_keychain(), NoGate(), budget=FireBudget(path=CLOUD_FIRES), git_env=auth, time_limit_min=30
        )
        record = executor(spec, worktree, OUT / run_id)
        heads = subprocess.run(
            ["git", "ls-remote", "origin", f"refs/heads/claude/{run_id}", f"refs/heads/ac/task-{run_id}"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
            env={**_environ(), **auth},
        ).stdout.split()
        report |= {"record": record.model_dump(), "checks": judge(record, heads)}
        report["ok"] = all(report["checks"].values())
    except Exception:
        report |= {"ok": False, "error": traceback.format_exc()[-3000:]}
    finally:
        if worktree.exists():
            subprocess.run(["git", "worktree", "remove", "--force", str(worktree)], cwd=ROOT, check=False)
    (OUT / "runner.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


def _environ() -> dict[str, str]:
    return dict(os.environ)


if __name__ == "__main__":
    sys.exit(main())
