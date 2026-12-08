"""Mac のディスクを空ける：Application Creator が作った Docker のイメージと、ビルドのキャッシュを消す。

受け口から動かす。

  {"kind": "try", "script": "try_cleanup.py", "args": []}

消すのは Application Creator のイメージ（application-creator-agent・application-creator-product）と、
ビルドのキャッシュ（次のビルドで作り直されるだけ）。
ほかのイメージやコンテナには触らない。最後に Colima の VM の空きを Mac に返す（fstrim）。
前後のディスクの空きと、消したものを runs/cleanup.json に残す。
"""

import json
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

from application_creator.adapters.images import prune_application_creator_images

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "cleanup.json"


def run(*command: str) -> str:
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    return (done.stdout + done.stderr).strip()


def measure() -> dict[str, object]:
    free_gb = round(shutil.disk_usage(Path.home()).free / 1024**3, 1)
    return {
        "mac_free_gb": free_gb,
        "colima": run("du", "-sh", str(Path.home() / ".colima"), str(Path.home() / ".lima")),
        "docker": run("docker", "system", "df"),
    }


def main() -> int:
    report: dict[str, object] = {"before": measure()}
    try:
        report["removed_images"] = prune_application_creator_images(keep=set())
        report["builder_prune"] = run("docker", "builder", "prune", "-af")[-300:]
        report["fstrim"] = run("colima", "ssh", "--", "sudo", "fstrim", "-av")
    except Exception:
        report["error"] = traceback.format_exc()
    report["after"] = measure()
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if "error" in report else 0


if __name__ == "__main__":
    sys.exit(main())
