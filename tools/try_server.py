"""M3 の確かめ：Mac で Application Creator サーバーを launchd で常駐させ、
作り物の実行が画面と API で見えるかを確かめる。

利用枠は使わない。

  uv run python tools/try_server.py > runs/M3-try.log 2>&1

結果はすべて runs/M3-try/ に残す（checks.json・error.txt・home/）。確かめたあとも、サーバーは動かしたままにする
（http://127.0.0.1:8765 をブラウザで開くと、この確かめの実行が見える）。外すときは：
  uv run python -m application_creator.server uninstall-launchd
8765 をほかのアプリが使っていたら、空いている次のポートを使う（checks.json の url）。
"""

import json
import os
import signal
import subprocess
import sys
import time
import traceback
import urllib.request
from pathlib import Path

from application_creator.adapters.images import ensure_agent_image
from application_creator.adapters.state import StateStore
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.runner.executors import DockerExecutor
from application_creator.runner.loop import Runner
from application_creator.server import launchd
from application_creator.server.keys import KeyStore

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M3-try"
ROLE = RoleSpec(name="実装役（作り物）", writable=["src/*"])
PLAN = Plan(
    plan_id="M3-try",
    tasks=[
        TaskSpec(
            task_id="T1",
            nodes=[
                NodeSpec(
                    name="design", role=ROLE, fake_script=[FakeAction(kind="write", path="src/a.py", content="a")]
                ),
                NodeSpec(
                    name="impl", role=ROLE, fake_script=[FakeAction(kind="bash", command="echo 実装した; sleep 1")]
                ),
            ],
        ),
        TaskSpec(
            task_id="T2",
            nodes=[NodeSpec(name="impl", role=ROLE, fake_script=[FakeAction(kind="write", path="README.md")])],
        ),
    ],
)


def free_port() -> int:
    """8765 から順に、空いているポートを探す（ほかのアプリが使っていることがある）。"""
    for port in range(8765, 8800):
        if not launchd.port_in_use(port):
            return port
    raise RuntimeError("8765〜8799 に空いているポートが無い")


PORT = 0


HEADERS: dict[str, str] = {}  # 確かめの間だけ使う鍵（try_once が作る）


def get(path: str) -> tuple[int, str]:
    try:
        request = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", headers=HEADERS)
        with urllib.request.urlopen(request, timeout=5) as res:  # noqa: S310 - 手元のサーバー
            return res.status, res.read().decode("utf-8")
    except Exception as exc:
        return 0, str(exc)


def wait_health(home: Path, seconds: float) -> bool:
    """返事が、この home の Application Creator のものになるまで待つ（ほかのアプリの 200 を取り違えない）。"""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        status, body = get("/api/v1/health")
        if status == 200:
            try:
                if launchd.is_application_creator_health(json.loads(body), home):
                    return True
            except json.JSONDecodeError:
                pass
        time.sleep(0.5)
    return False


def server_pid() -> int | None:
    out = subprocess.run(["launchctl", "list", launchd.LABEL], capture_output=True, text=True, check=False).stdout
    for line in out.splitlines():
        if '"PID"' in line:
            return int(line.split("=")[1].strip().rstrip(";"))
    return None


def try_once() -> dict[str, bool]:
    repo, home = OUT / "repo", OUT / "home"
    repo.mkdir(parents=True)
    (repo / "README.md").write_text("# M3 の確かめ\n")
    ident = ["-c", "user.name=application-creator", "-c", "user.email=Application Creator@example.com"]
    for args in (["init", "-q", "-b", "main"], [*ident, "add", "-A"], [*ident, "commit", "-q", "-m", "init"]):
        subprocess.run(["git", *args], cwd=repo, check=True)
    store = StateStore(home / "state.db")
    store.load_plan(PLAN)
    image = ensure_agent_image(install_sdk=False, install_emulator=False)
    Runner(store=store, repo=repo, home=home, executor=DockerExecutor(image)).run()

    secret, _ = KeyStore(home.resolve()).create("try_server", "cli", ["read"])
    HEADERS["Authorization"] = f"Bearer {secret}"
    global PORT  # noqa: PLW0603 - この確かめの中だけで使うポート
    PORT = free_port()
    launchd.install(home.resolve(), PORT)
    up = wait_health(home.resolve(), 30)
    overview = json.loads(get("/api/v1/products/local/overview")[1]) if up else {}
    traces = json.loads(get("/api/v1/products/local/traces?limit=200")[1])["items"] if up else []
    screen = get("/")
    pid = server_pid()
    if pid:
        os.kill(pid, signal.SIGKILL)
        time.sleep(1)
    back = wait_health(home.resolve(), 30)
    return {
        "launchd で起動して API が答えた": up,
        "画面が返った": screen[0] == 200 and '<div id="root">' in screen[1],
        "タスクの状態が見える": {t["task_id"]: t["status"] for t in overview.get("tasks", [])}
        == {"T1": "done", "T2": "waiting_human"},
        "トレースが見える": bool(traces) and any(s["name"] == "run T1-impl" for s in traces[0]["spans"]),
        "落とすと launchd が起こし直した": bool(pid) and back and server_pid() not in (None, pid),
    }


def main() -> int:
    subprocess.run(["rm", "-rf", str(OUT)], check=True)
    OUT.mkdir(parents=True)
    try:
        checks = try_once()
    except Exception:
        (OUT / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        (OUT / "checks.json").write_text(
            json.dumps({"passed": False, "stopped": "error.txt を見る"}, ensure_ascii=False)
        )
        return 1
    result = {
        "passed": all(checks.values()),
        "checks": checks,
        "url": f"http://127.0.0.1:{PORT}",
        "port_8765_in_use": launchd.port_in_use(8765),
    }
    (OUT / "checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
