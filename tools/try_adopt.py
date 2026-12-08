"""M9：手持ちのリポジトリを取り込み、Issue が自動で直るかを、常駐の Application Creator で確かめる。受け口から動かす：

  {"kind": "try", "script": "try_adopt.py", "args": ["owner/名前", "Issue の題", "Issue の本文"]}

前に try_service.py --no-check で常駐を起こしておく（画面の URL は runs/M8-try/checks.json）。

1. 画面の API で、リポジトリの取り込みを頼む。fleet が clone して登録し、取り込みのタスク（A001）を積む
2. A001 が main にマージされるまで待つ（取り込み役 → 形の検査 → PR → CI → マージ）
3. そのリポジトリに Issue を 1 つ立て、ラベル application-creator を付ける
4. ランナーが Issue を拾い、直して（または機能として始めて）、Issue を閉じるまで待つ

途中で止まったら、そのときの状態を残して終わる。結果は runs/M9-try/checks.json。
取り込みは消さない（人のリポジトリなので）。止めるときは、画面の「自動の仕事を止める」か、受け口の stop。
"""

import json
import sys
import time
import traceback
from pathlib import Path
from typing import Any

import httpx

from application_creator.adapters.github import GitHub
from application_creator.adapters.keychain import GITHUB_PAT_SERVICE, read_secret
from application_creator.core.improvement import SIGNAL_LABEL
from application_creator.core.products import name_from_repo

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M9-try"
SERVICE = ROOT / "runs" / "M8-try" / "checks.json"
DONE = ("done",)
STUCK = ("waiting_human", "failed")


def wait_for(fn: Any, timeout_s: float, every_s: float = 10.0) -> Any:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            if (value := fn()) is not None:
                return value
        except httpx.HTTPError:
            pass
        time.sleep(every_s)
    raise TimeoutError(f"{timeout_s:.0f} 秒待っても進まなかった")


def task_of(http: httpx.Client, name: str, task_id: str) -> dict[str, Any] | None:
    rows = http.get(f"/p/{name}/api/tasks").json()["tasks"]
    return next((t for t in rows if t["task_id"] == task_id), None)


def settled(http: httpx.Client, name: str, task_id: str) -> dict[str, Any] | None:
    """タスクが終わったか、人の確認待ちで止まったら、その行。まだなら None。"""
    task = task_of(http, name, task_id)
    return task if task is not None and task["status"] in (*DONE, *STUCK) else None


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        raise SystemExit("使い方：try_adopt.py owner/名前 'Issue の題' 'Issue の本文'")
    repo, title, body = argv
    OUT.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {"repo": repo, "checks": {}}
    checks: dict[str, bool] = result["checks"]
    try:
        url = json.loads(SERVICE.read_text(encoding="utf-8"))["url"]
        http = httpx.Client(base_url=url, timeout=30)
        name = name_from_repo(repo)
        result["product"] = name
        listed = {p["name"] for p in http.get("/api/products").json()["products"]}
        if name not in listed:
            http.post("/api/products/adopt", json={"repo": repo}).raise_for_status()

        def registered() -> bool | None:
            return True if name in {p["name"] for p in http.get("/api/products").json()["products"]} else None

        wait_for(registered, 10 * 60)
        checks["取り込んで登録した"] = True
        adoption = wait_for(lambda: settled(http, name, "A001"), 90 * 60, 30)
        result["adoption"] = adoption
        checks["取り込みの PR がマージされた"] = adoption["status"] == "done"
        if adoption["status"] != "done":
            raise RuntimeError(f"取り込みが止まった：{adoption.get('reason')}")

        owner, repo_name = repo.split("/")
        gh = GitHub(owner, repo_name, read_secret(GITHUB_PAT_SERVICE))
        issue = gh.open_issue(title, body, [SIGNAL_LABEL])
        result["issue"] = issue

        def picked() -> dict[str, Any] | None:
            items = http.get(f"/p/{name}/api/improvements").json()["items"]
            return next((i for i in items if i["issue"] == issue), None)

        row = wait_for(picked, 20 * 60, 30)
        result["triage"] = row
        checks["Issue を拾った"] = True
        task_id = row["task_id"]
        if row["verdict"] in ("feature", "feature_done"):
            feature = wait_for(lambda: settled(http, name, task_id), 3 * 60 * 60, 60)
            result["feature"] = feature
            checks["機能として要件定義から始まった"] = True
        else:
            fix = wait_for(lambda: settled(http, name, task_id), 2 * 60 * 60, 60)
            result["fix"] = fix
            checks["直しの PR がマージされた"] = fix["status"] == "done"
            checks["Issue が閉じた"] = gh.issue(issue)["state"] == "closed"
    except BaseException:
        (OUT / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        result["stopped"] = "error.txt を見る"
    result["passed"] = bool(checks) and all(checks.values()) and "stopped" not in result
    (OUT / "checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
