"""受け口の見張りの片付け（jobs/housekeeping.py）を、Mac で一度だけ動かして確かめる。

受け口から動かす。

  {"kind": "try", "script": "try_housekeeping.py", "args": []}

見張りが手の空いたときにすることと同じ片付けをする（作り直せるキャッシュと、期間を過ぎた記録。ADR 0107）。
この試し自身が `uv run` の下で動くので、uv のキャッシュは「uv が動いている」で飛ばすのが正しい振る舞い。
前後の uv のキャッシュの大きさとディスクの空きを runs/housekeeping-try.json に残す。
"""

import json
import subprocess
import sys
from pathlib import Path

from application_creator.jobs.housekeeping import HOME, Housekeeper

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "housekeeping-try.json"


def uv_cache_size() -> str:
    where = subprocess.run(["uv", "cache", "dir"], capture_output=True, text=True, check=False).stdout.strip()
    if not where:
        return "?"
    du = subprocess.run(["du", "-sh", where], capture_output=True, text=True, check=False)
    return du.stdout.strip() or du.stderr.strip()


def main() -> int:
    before = uv_cache_size()
    report = Housekeeper(ROOT, home=HOME if HOME.is_dir() else None).run()
    ok = all(
        isinstance(step, dict) and step.get("exit_code") == 0
        for step in (report["image_prune"], report["builder_prune"])
    ) and str(report["uv_cache"]).startswith(("cleaned", "skipped"))
    result = {"ok": ok, "uv_cache_size_before": before, "uv_cache_size_after": uv_cache_size(), "report": report}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
