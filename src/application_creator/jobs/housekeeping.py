"""受け口の見張りの片付け：手が空いているときに、作り直せるキャッシュを定期的に消して Mac のディスクを守る。

8GB の Mac では、役のイメージを作り直すたびに Docker のビルドのキャッシュがたまり（2026-12-11 に 5.8GB）、
uv のキャッシュも 18GB にふくらんだ。ランナーは起きるときだけ片付ける（adapters/images.py）ので、
常駐の間はたまり続ける。

消すのは作り直せるものだけ。
- Docker の名前の無い古い層と、24 時間使っていないビルドのキャッシュ
  （名前のあるイメージ・コンテナ・ボリュームには触らない）
- そのあと Colima の VM の空きを Mac に返す（fstrim）
- uv のキャッシュ（`uv cache clean`。次の uv sync で取り直すだけ）。
  ただし Claude のデスクトップアプリが動いているあいだは消さない（アプリがそのキャッシュにある道具を使う）。
  uv が動いているあいだも消さない
記録は、人が決めた残す期間（retention.py、#204、ADR 0107）を過ぎたものだけを片付ける（実行ごとのログは 60 日など）。
結果は runs/jobs/housekeeping.json に残す。

決まったコマンドを起こすだけにする（jobs はほかの層を使わない）。
"""

import json
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from application_creator.jobs import retention

INTERVAL_S = 6 * 3600  # 前の片付けからこれだけ過ぎたら、手が空いたときにまた片付ける
RETRY_S = 30 * 60  # uv のキャッシュを飛ばしたときは、これだけ過ぎたらまた試す（アプリを閉じている間に消す）
BUILD_CACHE_KEEP = "24h"  # 今作ったばかりのビルドのキャッシュは残す（次の作り直しを速くする）
CLAUDE_APP = "Claude.app/Contents/MacOS/Claude"  # デスクトップアプリの本体（pgrep -f で探す）
HOME = Path.home() / "Private" / "Tech" / "Dev" / "application-creator-home"  # 常駐のアプリの置き場所（M8）

Run = Callable[[list[str]], tuple[int, str]]


def _run(command: list[str]) -> tuple[int, str]:
    done = subprocess.run(command, capture_output=True, text=True, check=False, timeout=600)
    return done.returncode, (done.stdout + done.stderr).strip()


class Housekeeper:
    def __init__(
        self,
        root: Path,
        uv: str = "uv",
        run: Run | None = None,
        interval_s: float = INTERVAL_S,
        clock: Callable[[], float] = time.time,
        home: Path | None = None,
    ) -> None:
        self.root = root
        self.home = home  # アプリの置き場所。None なら記録は片付けない
        self.record = root / "runs" / "jobs" / "housekeeping.json"
        self.uv = uv
        self._command = run or _run
        self.interval_s = interval_s
        self.clock = clock

    def _call(self, command: list[str]) -> tuple[int, str]:
        """道具が無い・時間がかかりすぎるときも、ほかの片付けは続ける。"""
        try:
            return self._command(command)
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            return 127, f"{type(exc).__name__}: {exc}"

    def due(self) -> bool:
        try:
            last = json.loads(self.record.read_text(encoding="utf-8"))
            passed = self.clock() - float(last["at"])
        except (OSError, ValueError, KeyError, TypeError):
            return True
        uv_skipped = str(last.get("uv_cache", "")).startswith("skipped")
        return passed >= self.interval_s or (uv_skipped and passed >= RETRY_S)

    def _running(self, *pgrep: str) -> bool:
        return self._call(["pgrep", *pgrep])[0] == 0

    def _uv_cache(self) -> str:
        if self._running("-f", CLAUDE_APP):
            return "skipped: Claude のアプリが動いている"
        if self._running("-x", "uv") or self._running("-x", "uvx"):
            return "skipped: uv が動いている"
        code, out = self._call([self.uv, "cache", "clean"])
        return "cleaned" if code == 0 else f"failed: {out[-300:]}"

    def _retention(self) -> dict[str, object]:
        """残す期間を過ぎた記録を片付ける。失敗しても、ほかの片付けの記録は残す。"""
        if self.home is None:
            return {"skipped": "置き場所が無い"}
        try:
            return dict(retention.tidy(self.home, self.root, now=self.clock()))
        except OSError as exc:
            return {"failed": f"{type(exc).__name__}: {exc}"}

    def run(self) -> dict[str, object]:
        report: dict[str, object] = {"at": self.clock(), "mac_free_gb_before": _free_gb()}
        steps = {
            "image_prune": ["docker", "image", "prune", "-f"],
            "builder_prune": ["docker", "builder", "prune", "-af", "--filter", f"until={BUILD_CACHE_KEEP}"],
            "fstrim": ["colima", "ssh", "--", "sudo", "fstrim", "-a"],
        }
        for name, command in steps.items():
            code, out = self._call(command)
            report[name] = {"exit_code": code, "tail": out[-300:]}
        report["uv_cache"] = self._uv_cache()
        report["retention"] = self._retention()
        report["mac_free_gb_after"] = _free_gb()
        self.record.parent.mkdir(parents=True, exist_ok=True)
        self.record.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return report


def _free_gb() -> float:
    return round(shutil.disk_usage(Path.home()).free / 1024**3, 1)
