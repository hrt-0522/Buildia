"""Colima を止めて、同じ設定で起こし直す（受け口から動かす）。中のイメージやコンテナは消さない。

  {"kind": "try", "script": "try_colima_restart.py", "args": []}

Mac のディスクがいっぱいになったあと、Colima の中の Docker が I/O エラーを返し続けたときのためのもの。
起こし直したあとに Docker が読めるかを確かめ、結果を runs/colima-restart.json に残す。
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "colima-restart.json"


def run(*command: str, timeout: int = 600) -> dict[str, object]:
    try:
        done = subprocess.run(command, capture_output=True, text=True, check=False, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"command": " ".join(command), "exit_code": None, "output": "時間切れ"}
    return {"command": " ".join(command), "exit_code": done.returncode, "output": (done.stdout + done.stderr)[-3000:]}


def main() -> int:
    steps = [
        run("colima", "status"),
        run("colima", "stop"),
        run("colima", "start"),
        run("docker", "images"),
        run("docker", "system", "df"),
    ]
    ok = steps[3]["exit_code"] == 0
    report = {"docker_ok": ok, "mac_free_gb": round(shutil.disk_usage(Path.home()).free / 1024**3, 1), "steps": steps}
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
