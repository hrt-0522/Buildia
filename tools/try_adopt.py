"""M9：手持ちのリポジトリを取り込み、Issue が自動で直るかを、常駐の Application Creator で確かめる。受け口から動かす：

  {"kind": "try", "script": "try_adopt.py", "args": ["owner/名前", "Issue の題", "Issue の本文", "fix"]}

4 つめ（fix か feature）は省略できる。

前に try_service.py --no-check で常駐を起こしておく（画面の URL は runs/M8-try/checks.json）。

1. 画面の API で、リポジトリの取り込みを頼む。fleet が clone して登録し、取り込みのタスク（A001）を積む
2. A001 が main にマージされるまで待つ（取り込み役 → 形の検査 → PR → CI → マージ）
3. そのリポジトリに Issue を 1 つ立て、ラベル application-creator を付ける
4. ランナーが Issue を拾い、直して（または機能として要件定義から作って）、Issue を閉じるまで待つ。
   直しのタスクが終わったら仕分けを読み直し、機能に回っていれば、機能のタスクがすべて終わるまで追う
5. 4 つめの引数（fix か feature）があれば、仕分けがそのとおりかも確かめる

途中で止まったら、そのときの状態を残して終わる。結果は runs/M9-try/checks.json。
取り込みは消さない（人のリポジトリなので）。止めるときは、画面の「自動の仕事を止める」か、受け口の stop。
"""

import atexit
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
from application_creator.server.keys import KeyStore

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M9-try"
SERVICE = ROOT / "runs" / "M8-try" / "checks.json"
DONE = ("done",)
STUCK = ("waiting_human", "failed")
KINDS = ("fix", "feature")


def api_items(http: httpx.Client, path: str) -> list[dict[str, Any]]:
    """API の一覧（/api/v1…）を 1 ページ（200 件まで）読む。"""
    found: list[dict[str, Any]] = http.get(f"/api/v1{path}", params={"limit": 200}).json()["items"]
    return found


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
    rows = api_items(http, f"/products/{name}/tasks")
    return next((t for t in rows if t["task_id"] == task_id), None)


def settled(http: httpx.Client, name: str, task_id: str) -> dict[str, Any] | None:
    """タスクが終わったか、人の確認待ちで止まったら、その行。まだなら None。"""
    task = task_of(http, name, task_id)
    return task if task is not None and task["status"] in (*DONE, *STUCK) else None


def kind_of(row: dict[str, Any]) -> str:
    """仕分けの行から、直しか機能か。機能に回すと verdict が feature（終われば feature_done）になる。"""
    return "feature" if row["verdict"] in ("feature", "feature_done") else "fix"


def feature_state(tasks: list[dict[str, Any]], feature_id: str) -> str | None:
    """機能 F00x と、計画で展開した F00x-* の行き着いた先。すべて done なら done、どれかが止まれば止まった状態。"""
    mine = [t for t in tasks if t["task_id"] == feature_id or t["task_id"].startswith(f"{feature_id}-")]
    if not any(t["task_id"] == feature_id for t in mine):
        return None
    if stuck := next((t["status"] for t in mine if t["status"] in STUCK), None):
        return str(stuck)
    if all(t["status"] in DONE for t in mine) and len(mine) > 1:
        return "done"
    return None


def kind_checks(expected: str | None, actual: str) -> dict[str, bool]:
    return {} if expected is None else {f"仕分けが期待どおり（{expected}）": expected == actual}


def follow(
    http: httpx.Client,
    gh: GitHub,
    name: str,
    row: dict[str, Any],
    issue: int,
    expected: str | None,
    result: dict[str, Any],
) -> None:
    """拾った Issue を、直しなら直しのマージまで、機能に回ったら機能のタスクがすべて終わるまで追う。"""
    checks: dict[str, bool] = result["checks"]

    def picked() -> dict[str, Any] | None:
        items = api_items(http, f"/products/{name}/improvements")
        return next((i for i in items if i["issue"] == issue), None)

    first = wait_for(lambda: settled(http, name, row["task_id"]), 2 * 60 * 60, 60)
    row = picked() or row  # 直しのタスクが終わったあとの仕分け。機能に回っていれば feature
    result["triage"] = row
    kind = kind_of(row)
    result["kind"] = kind
    checks.update(kind_checks(expected, kind))
    if kind == "feature":
        feature_id = row["task_id"]
        checks["機能として要件定義から始まった"] = True

        def finished() -> str | None:
            return feature_state(api_items(http, f"/products/{name}/tasks"), feature_id)

        state = wait_for(finished, 4 * 60 * 60, 60)
        result["feature"] = {"task_id": feature_id, "status": state}
        checks["機能のタスクがすべてマージされた"] = state == "done"
    else:
        result["fix"] = first
        checks["直しの PR がマージされた"] = first["status"] == "done"
    checks["Issue が閉じた"] = wait_for(lambda: True if gh.issue(issue)["state"] == "closed" else None, 15 * 60, 30)


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4) or (len(argv) == 4 and argv[3] not in KINDS):
        raise SystemExit("使い方：try_adopt.py owner/名前 'Issue の題' 'Issue の本文' [fix|feature]")
    repo, title, body = argv[:3]
    expected = argv[3] if len(argv) == 4 else None
    OUT.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {"repo": repo, "checks": {}}
    checks: dict[str, bool] = result["checks"]
    try:
        service = json.loads(SERVICE.read_text(encoding="utf-8"))
        store = KeyStore(Path(service["root"]))
        secret, key = store.create("try_adopt", "cli", ["read", "operate"])
        atexit.register(store.revoke, key.key_id)  # 確かめの間だけ使う鍵
        http = httpx.Client(base_url=service["url"], timeout=30, headers={"Authorization": f"Bearer {secret}"})
        name = name_from_repo(repo)
        result["product"] = name
        listed = {p["name"] for p in api_items(http, "/products")}
        if name not in listed:
            http.post("/api/v1/adoptions", json={"repo": repo}).raise_for_status()

        def registered() -> bool | None:
            return True if name in {p["name"] for p in api_items(http, "/products")} else None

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
            items = api_items(http, f"/products/{name}/improvements")
            return next((i for i in items if i["issue"] == issue), None)

        row = wait_for(picked, 20 * 60, 30)
        result["triage"] = row
        checks["Issue を拾った"] = True
        follow(http, gh, name, row, issue, expected, result)
    except BaseException:
        (OUT / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        result["stopped"] = "error.txt を見る"
    result["passed"] = bool(checks) and all(checks.values()) and "stopped" not in result
    (OUT / "checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
