"""クラウドのセッションを起こす回数の柵（M19、ADR 0060）。

予定タスクの上限（1 時間に 30 回、アカウントで 100 回）より低く、1 時間に per_hour 回までにする。
起こした時刻をファイルに残し、ランナーを起こし直しても数え直さない。
"""

import json
import threading
from pathlib import Path

HOUR_S = 3600.0


class FireBudget:
    def __init__(self, per_hour: int = 10, path: Path | None = None) -> None:
        self.per_hour = per_hour
        self.path = path
        self._lock = threading.Lock()
        self._fires = self._load()

    def _load(self) -> list[float]:
        if self.path is None or not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return sorted(float(t) for t in data["fires"])
        except (ValueError, KeyError, TypeError):
            return []

    def take(self, now: float) -> float | None:
        """1 回ぶんを使う。使えれば None、使えなければ次に使える時刻（UNIX 秒）を返す。"""
        with self._lock:
            self._fires = [t for t in self._fires if t > now - HOUR_S]
            if len(self._fires) >= self.per_hour:
                return (self._fires[0] if self._fires else now) + HOUR_S
            self._fires.append(now)
            if self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps({"fires": self._fires}), encoding="utf-8")
            return None
