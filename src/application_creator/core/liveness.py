"""ランナーが生きているかの決まり（#21）。

ランナーは HEARTBEAT_S ごとに印を書き、サーバーは STALE_S より古ければ落ちたとみなす。
"""

HEARTBEAT_S = 5.0
STALE_S = 30.0


def alive(heartbeat: float | None, now: float, stale_s: float = STALE_S) -> bool:
    return heartbeat is not None and now - heartbeat < stale_s
