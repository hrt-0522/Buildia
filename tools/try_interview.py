"""M6 の確かめ：Mac で、画面の対話（要求定義）から要求書を作り、そのまま機能の流れ（M5）が main まで進むか。
本物の役（聞き手・調査役・…）と本物の GitHub を使う。利用枠を使う。受け口から動かす：

  {"kind": "try", "script": "try_interview.py", "args": []}

人の役は、決まった答えを返す台本（ANSWERS）。人が答えを書かないため。
- 試しのプロダクトのリポジトリ（private、baton-trial-interview-<日時>）を作る
- 常駐のランナー（daemon）とサーバーを、この中で起こす
- サーバーの API（画面と同じもの）で対話を始め、聞き手の番が来るたびに台本の答えを送る
- 聞き手が「始められる」と言うか、台本が尽きたら「この要求書で始める」を押す
- 機能のすべてのタスクが終わるか止まるまで待つ

結果は runs/M6-try/ に残す（checks.json、error.txt、home/、プロダクトのリポジトリ）。
"""

import json
import socket
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any

import httpx
import uvicorn

from application_creator.adapters.github import GitHub
from application_creator.adapters.keychain import GITHUB_PAT_SERVICE, read_secret
from application_creator.adapters.state import StateStore
from application_creator.runner.__main__ import main as runner_main
from application_creator.runner.product import init_product_repo
from application_creator.server.app import create_app
from application_creator.server.keys import KeyStore

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M6-try"
TITLE = "Markdown の目次を作る CLI"
FIRST = "Markdown ファイルの見出しから目次を作る CLI がほしい。Python で、標準ライブラリだけで作りたい。"
ANSWERS = [
    "見出しは # から ### まで。出力は Markdown の箇条書きで、標準出力に出す。"
    "リンクは GitHub と同じ形のアンカー（小文字、空白はハイフン）にする。",
    "ファイルが無いときは、標準エラーに理由を出して終了コード 1。コードブロックの中の # は見出しにしない。"
    "同じ見出しが 2 回出たら、GitHub と同じく -1 を付ける。",
    "それで大丈夫です。始めてください。",
]
TALK_TIMEOUT_S = 20 * 60
FEATURE_TIMEOUT_S = 90 * 60


IV = "/api/v1/products/local/interviews"


def tasks_of(api: httpx.Client) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = api.get("/api/v1/products/local/tasks", params={"limit": 200}).json()["items"]
    return found


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


RUNNER_ERRORS: list[str] = []


def wait_for(fn, timeout_s: float, every_s: float = 5.0):  # type: ignore[no-untyped-def]
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if RUNNER_ERRORS:
            raise RuntimeError("ランナーが落ちた：\n" + RUNNER_ERRORS[0])
        if (value := fn()) is not None:
            return value
        time.sleep(every_s)
    raise TimeoutError(f"{timeout_s} 秒待っても進まなかった")


def start_server(home: Path) -> httpx.Client:
    """サーバーを別のスレッドで起こし、答えるようになるまで待つ。"""
    port = free_port()
    home.mkdir(parents=True, exist_ok=True)
    server = uvicorn.Server(uvicorn.Config(create_app(home), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True, name="server").start()
    secret, _ = KeyStore(home).create("try_interview", "cli", ["read", "operate"])
    api = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30, headers={"Authorization": f"Bearer {secret}"})

    def up() -> bool | None:
        try:
            return True if api.get("/api/v1/health").status_code == 200 else None
        except httpx.TransportError:
            return None  # まだ起きていない

    wait_for(up, 60, 0.5)
    return api


def my_turn(api: httpx.Client, iid: str) -> dict[str, object] | None:
    """人の番（聞き手が答え終わった）か、聞き手が止まったら、対話の中身を返す。"""
    detail: dict[str, object] = api.get(IV + f"/{iid}").json()
    return detail if detail["status"] in ("waiting_input", "waiting_human") else None


def try_once() -> dict[str, object]:
    pat = read_secret(GITHUB_PAT_SERVICE)
    owner = GitHub("-", "-", pat).login()
    name = time.strftime("baton-trial-interview-%Y%m%d-%H%M%S")
    repo, home = OUT / name, OUT / "home"
    init_product_repo(GitHub(owner, name, pat), repo, TITLE)
    started = time.monotonic()

    # 常駐のランナー（受け口の Mac で、本物のコンテナと GitHub を使う）と、サーバー
    args = ["daemon", "--repo", str(repo), "--home", str(home), "--github"]

    def run_runner() -> None:
        try:
            runner_main(args)
        except BaseException:
            RUNNER_ERRORS.append(traceback.format_exc())

    threading.Thread(target=run_runner, daemon=True, name="runner").start()
    api = start_server(home)

    # 対話：画面と同じ API で、台本の答えを送る
    iid = api.post(IV, json={"title": TITLE, "text": FIRST}).json()["interview_id"]
    answers = list(ANSWERS)
    while True:
        detail = wait_for(lambda: my_turn(api, iid), TALK_TIMEOUT_S)
        if detail["status"] == "waiting_human" or detail["ready"] or not answers:
            break
        api.post(IV + f"/{iid}/messages", json={"text": answers.pop(0)}).raise_for_status()
        wait_for(lambda: None if api.get(IV + f"/{iid}").json()["pending"] else True, 120, 2)
    talk_minutes = round((time.monotonic() - started) / 60, 1)
    if detail["status"] == "waiting_human":
        raise RuntimeError(f"聞き手が答えられずに止まった：{json.dumps(detail, ensure_ascii=False)[:2000]}")
    api.post(IV + f"/{iid}/start", json={}).raise_for_status()
    feature = wait_for(lambda: api.get(IV + f"/{iid}").json()["feature_id"], 300, 3)

    # 機能の流れ：すべてのタスクが終わるか、止まるまで
    def settled() -> bool | None:
        tasks = [t for t in tasks_of(api) if t["task_id"].startswith(feature)]
        feature_done = any(t["task_id"] == feature and t["status"] == "done" for t in tasks)
        if any(t["status"] == "waiting_human" for t in tasks):
            return True
        if feature_done and len(tasks) > 1 and all(t["status"] == "done" for t in tasks):
            return True
        return None

    wait_for(settled, FEATURE_TIMEOUT_S, 15)
    minutes = round((time.monotonic() - started) / 60, 1)

    gh = GitHub(owner, name, pat)
    gh.fetch(repo)
    store = StateStore(home / "state.db")
    final = api.get(IV + f"/{iid}").json()
    tasks = []
    for t in tasks_of(api):
        pr = gh.pull(t["pr_number"]) if t["pr_number"] else {}
        tasks.append({**t, "merged": bool(pr.get("merged"))})
    on_main = (
        subprocess.run(
            ["git", "cat-file", "-e", f"origin/main:docs/baton/{feature}/request.md"], cwd=repo, check=False
        ).returncode
        == 0
    )
    expanded = [t for t in tasks if t["task_id"] != feature]
    return {
        "repo": f"https://github.com/{owner}/{name}",
        "minutes": minutes,
        "talk_minutes": talk_minutes,
        "checks": {
            "対話で聞き手が答えた": sum(m["speaker"] == "listener" for m in final["messages"]) >= 1,
            "要求書の下書きができた": bool(final["draft"]),
            "要求書から機能が始まった": bool(final["feature_id"]),
            "要求書が main にある": on_main,
            "計画からタスクが 2 つ以上できた": len(expanded) >= 2,
            "すべてのタスクが終わった": all(t["status"] == "done" for t in tasks),
            "すべての PR がマージされた": all(t["merged"] for t in tasks),
        },
        "interview": final,
        "tasks": tasks,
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
