"""M7 の確かめ：main の E2E をわざと壊すと、Issue → 改善項目 → 修正 → マージまで自動で回るか。
本物の役と本物の GitHub を使う。利用枠を使う。受け口から動かす：

  {"kind": "try", "script": "try_improve.py", "args": []}

1. 試しのプロダクトのリポジトリ（private、baton-trial-improve-<日時>）を作り、常駐のランナー（daemon）をこの中で起こす
2. 要求書（tools/samples/M7-request.md）の機能を inbox に置き、すべてのタスクが終わるまで待つ
   土台役が、定期の E2E とベンチマークのワークフロー（baton-signals）を書く。main で一度通ることを確かめる
3. 人の役として、main の E2E を壊す PR を入れる（CI を待たずにマージする。人がうっかり壊した、の代わり）
   壊し方：`src/wordstat/core.py` の `count_words` を、1 つ多く数えるものに差し替える行を末尾に足す
4. baton-signals が Issue（ラベル baton）を立て、ランナーが改善項目にし、直してマージするまで待つ
5. 直したあとの main で、baton-signals が通ることを確かめる

結果は runs/M7-try/ に残す（checks.json、error.txt、home/、プロダクトのリポジトリ）。
"""

import json
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any

import httpx

from application_creator.adapters.github import GitHub
from application_creator.adapters.keychain import GITHUB_PAT_SERVICE, read_secret
from application_creator.adapters.state import StateStore
from application_creator.core.plan import Plan
from application_creator.roles import feature_flow
from application_creator.runner.__main__ import main as runner_main
from application_creator.runner.product import init_product_repo

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M7-try"
REQUEST = ROOT / "tools" / "samples" / "M7-request.md"
TITLE = "単語を数える CLI"
TARGET = "src/wordstat/core.py"
BREAK = (
    "\n\n# M7 の試し：人がうっかり壊した、の代わり（数が 1 つ多くなる）\n"
    "_application_creator_try_count_words = count_words\n\n\n"
    "def count_words(text: str) -> int:  # noqa: F811\n"
    "    return _application_creator_try_count_words(text) + 1\n"
)
FEATURE_TIMEOUT_S = 90 * 60
SIGNALS_TIMEOUT_S = 20 * 60
IMPROVE_TIMEOUT_S = 90 * 60
RUNNER_ERRORS: list[str] = []


def wait_for(fn, timeout_s: float, every_s: float = 15.0):  # type: ignore[no-untyped-def]
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if RUNNER_ERRORS:
            raise RuntimeError("ランナーが落ちた：\n" + RUNNER_ERRORS[0])
        if (value := fn()) is not None:
            return value
        time.sleep(every_s)
    raise TimeoutError(f"{timeout_s} 秒待っても進まなかった")


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


class Api:
    """確かめに使う GitHub の読み書き（ランナーの関門を通さない、人の役の操作も含む）。"""

    def __init__(self, owner: str, name: str, pat: str) -> None:
        self.base = f"/repos/{owner}/{name}"
        self.http = httpx.Client(
            base_url="https://api.github.com",
            headers={"Authorization": f"Bearer {pat}", "Accept": "application/vnd.github+json"},
            timeout=30,
        )

    def get(self, rest: str, **params: Any) -> Any:
        res = self.http.get(self.base + rest, params=params)
        res.raise_for_status()
        return res.json()

    def signals_run(self, sha: str) -> str | None:
        """main のそのコミットで動いた baton-signals の結論（終わっていなければ None）。"""
        runs = self.get("/actions/runs", head_sha=sha, event="push", per_page=100)["workflow_runs"]
        mine = [r for r in runs if r["name"] == "baton-signals"]
        if not mine or mine[0]["status"] != "completed":
            return None
        return str(mine[0]["conclusion"])

    def merge_without_ci(self, pr: int) -> None:
        """人の役：CI を待たずにマージする（main をわざと壊すため）。ランナーはこうしない。"""
        self.http.put(f"{self.base}/pulls/{pr}/merge", json={"merge_method": "squash"}).raise_for_status()


def settled(store: StateStore, prefix: str) -> bool | None:
    tasks = [t for t in store.tasks() if t.task_id.startswith(prefix)]
    if any(t.status == "waiting_human" for t in tasks):
        return True
    if tasks and all(t.status == "done" for t in tasks) and (prefix != "F" or len(tasks) > 1):
        return True
    return None


def main_head(gh: GitHub, repo: Path) -> str:
    gh.fetch(repo)
    return git(repo, "rev-parse", "origin/main")


def break_main(gh: GitHub, api: Api, repo: Path) -> tuple[int, str]:
    """main の E2E を壊す PR を作り、CI を待たずにマージする。壊したあとの main のコミットを返す。"""
    work = OUT / "break"
    gh.fetch(repo)
    git(repo, "worktree", "add", "-q", "-b", "chore/break-e2e", str(work), "origin/main")
    target = work / TARGET
    if not target.exists():
        raise RuntimeError(f"壊す場所 {TARGET} が無い。設計が要求書のパッケージの形に従っていない")
    target.write_text(target.read_text(encoding="utf-8") + BREAK, encoding="utf-8")
    ident = ["-c", "user.name=application-creator-try", "-c", "user.email=application-creator@localhost"]
    git(work, *ident, "commit", "-qam", "chore: count_words を差し替える（M7 の試しで、わざと壊す）")
    gh.push(work, "chore/break-e2e")
    pr = gh.ensure_pr("chore/break-e2e", "chore: count_words を差し替える（わざと壊す）", "M7 の試し。人の役。")
    api.merge_without_ci(pr)
    return pr, main_head(gh, repo)


def try_once() -> dict[str, object]:
    pat = read_secret(GITHUB_PAT_SERVICE)
    owner = GitHub("-", "-", pat).login()
    name = time.strftime("baton-trial-improve-%Y%m%d-%H%M%S")
    repo, home = OUT / name, OUT / "home"
    gh, api = GitHub(owner, name, pat), Api(owner, name, pat)
    init_product_repo(gh, repo, TITLE)
    started = time.monotonic()

    args = ["daemon", "--repo", str(repo), "--home", str(home), "--github", "--signal-poll-s", "60"]

    def run_runner() -> None:
        try:
            runner_main(args)
        except BaseException:
            RUNNER_ERRORS.append(traceback.format_exc())

    (home / "inbox").mkdir(parents=True, exist_ok=True)
    plan = Plan(plan_id="F001", tasks=[feature_flow("F001", TITLE, REQUEST.read_text(encoding="utf-8"))])
    (home / "inbox" / "F001.json").write_text(plan.model_dump_json(), encoding="utf-8")
    threading.Thread(target=run_runner, daemon=True, name="runner").start()
    wait_for(lambda: (home / "state.db").exists() or None, 300, 2)
    store = StateStore(home / "state.db")

    # 1. 機能を作る
    wait_for(lambda: settled(store, "F"), FEATURE_TIMEOUT_S)
    feature_minutes = round((time.monotonic() - started) / 60, 1)
    if any(t.status != "done" for t in store.tasks()):
        raise RuntimeError("機能のタスクが止まった：" + str([(t.task_id, t.status) for t in store.tasks()]))
    before = main_head(gh, repo)
    signals_before = wait_for(lambda: api.signals_run(before), SIGNALS_TIMEOUT_S)

    # 2. 人の役として壊す
    broke_at = time.monotonic()
    break_pr, broken = break_main(gh, api, repo)
    signals_broken = wait_for(lambda: api.signals_run(broken), SIGNALS_TIMEOUT_S)

    # 3. 改善項目ができて、直ってマージされるまで
    def improved() -> bool | None:
        rows = [r for r in store.improvements() if r.verdict == "new" and r.task_id]
        return settled(store, "K") if rows else None

    wait_for(improved, IMPROVE_TIMEOUT_S)
    improve_minutes = round((time.monotonic() - broke_at) / 60, 1)
    rows = store.improvements()
    item = next((r for r in rows if r.verdict == "new" and r.task_id), None)
    assert item is not None
    assert item.task_id is not None
    progress = store.progress(item.task_id)
    fix_pr = gh.pull(progress.pr_number) if progress.pr_number else {}
    signal_issue = gh.issue(item.issue)
    after = main_head(gh, repo)
    signals_after = wait_for(lambda: api.signals_run(after), SIGNALS_TIMEOUT_S)
    fixed_source = subprocess.run(
        ["git", "show", f"origin/main:{TARGET}"], cwd=repo, capture_output=True, text=True, check=False
    ).stdout
    return {
        "repo": f"https://github.com/{owner}/{name}",
        "feature_minutes": feature_minutes,
        "improve_minutes": improve_minutes,
        "checks": {
            "機能が main まで入った": all(t.status == "done" for t in store.tasks() if t.task_id.startswith("F")),
            "壊す前の main で baton-signals が通った": signals_before == "success",
            "壊した main で baton-signals が落ちた": signals_broken == "failure",
            "Issue から改善項目ができた": item.task_id is not None,
            "改善項目のタスクが終わった": store.task_state(item.task_id).status == "done",
            "直した PR がマージされた": bool(fix_pr.get("merged")),
            "入口の Issue が閉じた": signal_issue.get("state") == "closed",
            "壊した行が main から消えた": "_application_creator_try_count_words" not in fixed_source,
            "直した main で baton-signals が通った": signals_after == "success",
        },
        "break_pr": break_pr,
        "improvements": [r.__dict__ for r in rows],
        "item": {"task_id": item.task_id, "status": store.task_state(item.task_id).status, "reason": progress.reason},
        "tasks": [{"task_id": t.task_id, "status": t.status} for t in store.tasks()],
        "signals": {"before": signals_before, "broken": signals_broken, "after": signals_after},
        "cost_usd": round(sum(r.cost_usd or 0 for r in store.runs()), 2),
        "metrics": store.metrics_by_role(),
    }


def main() -> int:
    subprocess.run(["rm", "-rf", str(OUT)], check=True)
    OUT.mkdir(parents=True)
    try:
        result = try_once()
    except BaseException:
        (OUT / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        (OUT / "checks.json").write_text(json.dumps({"passed": False, "stopped": "error.txt を見る"}), encoding="utf-8")
        return 1
    checks = result["checks"]
    assert isinstance(checks, dict)
    result = {"passed": all(checks.values()), **result}
    (OUT / "checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
