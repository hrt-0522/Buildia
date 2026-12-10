"""SLO の計算（docs/slo.md、#114）。記録をどう読むかは知らない（adapters/analysis.py が読む）。

指標はどれも「良い出来事 ÷ 数える出来事」にそろえ、28 日の移動窓で数える。
知らせは予算の減り方で決める：1 時間の窓で 28 日分の予算の 2% 以上、または 6 時間の窓で 5% 以上を使ったら鳴らす
（Google SRE Workbook「Alerting on SLOs」の、窓を 2 つ使うやり方）。
"""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

WINDOW_S = 28 * 86400.0
MINUTE_S = 60.0
RECOVERY_LIMIT_S = 120.0
INTAKE_LIMIT_S = 15 * 60.0
DEPLOY_LIMIT_S = 24 * 3600.0
BURN_RULES: tuple[tuple[float, float], ...] = ((3600.0, 0.02), (6 * 3600.0, 0.05))


@dataclass(frozen=True)
class Objective:
    key: str
    title: str
    target: float


OBJECTIVES: tuple[Objective, ...] = (
    Objective("fleet_up", "fleet が止まらない", 0.99),
    Objective("recovery", "落ちても 2 分以内に続きから戻る", 0.99),
    Objective("intake", "入口の Issue を 15 分以内に仕分ける", 0.99),
    Objective("merge_on_green", "CI が通っていないコミットをマージしない", 1.0),
    Objective("fresh_deploy", "main にマージしてから 24 時間以内に常駐が新しいコードで動く", 0.95),
)


def objective(key: str) -> Objective:
    return next(o for o in OBJECTIVES if o.key == key)


@dataclass(frozen=True)
class Event:
    """数える出来事 1 つ。at はその良し悪しが決まった時刻（UNIX 秒）。"""

    at: float
    good: bool


@dataclass(frozen=True)
class Alert:
    key: str
    window_s: float
    consumed: float  # その窓で使った、28 日分の予算の割合（予算が 0 なら inf）
    threshold: float


@dataclass(frozen=True)
class Status:
    key: str
    title: str
    target: float
    good: int
    total: int
    alerts: list[Alert] = field(default_factory=list)

    @property
    def ratio(self) -> float | None:
        return self.good / self.total if self.total else None

    @property
    def met(self) -> bool | None:
        ratio = self.ratio
        return None if ratio is None else ratio >= self.target

    @property
    def budget_left(self) -> float | None:
        """残りの予算の割合。1 なら使っていない、0 以下なら使い切った。目標 100% は、1 件でも落ちたら 0。"""
        if not self.total:
            return None
        bad = self.total - self.good
        budget = (1 - self.target) * self.total
        if budget <= 0:
            return 0.0 if bad else 1.0
        return 1 - bad / budget


# 指標ごとの出来事の作り方


def fleet_minutes(
    beats: Sequence[float],
    stops: Sequence[float],
    *,
    now: float,
    slept: Sequence[tuple[float, float]] = (),
) -> list[Event]:
    """fleet の生きている印から、1 分ごとの出来事を作る。

    最初の印から今までの、終わった 1 分ずつを数える。印があれば良い。印が無い 1 分のうち、その終わりの時点で
    いちばん新しい記録が「止めた」（止めるスイッチや、決まった止め方）なら、動かしたくない時間なので数えない。
    Mac が眠っていた間（slept の (から, まで)。蓋を閉じたなど、要件で受け入れている止まり）も数えない。
    """
    if not beats:
        return []
    marks = sorted([(t, "beat") for t in beats] + [(t, "stop") for t in stops])
    first = max(min(beats), now - WINDOW_S)
    start = math.floor(first / MINUTE_S) * MINUTE_S
    events: list[Event] = []
    beat_minutes = {math.floor(t / MINUTE_S) for t in beats}
    index, latest = 0, None
    minute = start
    while minute + MINUTE_S <= now:
        end = minute + MINUTE_S
        while index < len(marks) and marks[index][0] < end:
            latest = marks[index][1]
            index += 1
        if math.floor(minute / MINUTE_S) in beat_minutes:
            events.append(Event(end, good=True))
        elif latest != "stop" and not any(a < end and minute < b for a, b in slept):
            events.append(Event(end, good=False))
        minute = end
    return events


def within(samples: Iterable[tuple[float, float]], *, limit_s: float) -> list[Event]:
    """(時刻, かかった秒) の並びを、上限の内か外かで出来事にする（戻るまでの時間、仕分けまでの時間）。"""
    return [Event(at, good=seconds <= limit_s) for at, seconds in samples]


def fresh_deploy(
    merges: Sequence[float], starts: Sequence[tuple[float, float]], *, now: float, limit_s: float = DEPLOY_LIMIT_S
) -> list[Event]:
    """main のマージ（コミットの時刻）ごとに、期限までに、それを含むコードで常駐が起きたか。

    starts は (起きた時刻, 動かしたコードのコミットの時刻)。main は squash マージで一直線なので、コミットの時刻が
    マージの時刻より後なら、そのマージを含む。期限がまだ来ていないマージは数えない。
    """
    events = []
    for merged in merges:
        deadline = merged + limit_s
        ran = sorted(at for at, commit in starts if commit >= merged and merged <= at <= deadline)
        if ran:
            events.append(Event(ran[0], good=True))
        elif deadline <= now:
            events.append(Event(deadline, good=False))
    return events


def merge_checks(results: Iterable[tuple[float, bool]]) -> list[Event]:
    """(マージした時刻, その時のコミットの CI が通っていたか)。"""
    return [Event(at, good=green) for at, green in results]


# まとめ


def evaluate(o: Objective, events: Iterable[Event], *, now: float, window_s: float = WINDOW_S) -> Status:
    inside = [e for e in events if now - window_s < e.at <= now]
    good = sum(1 for e in inside if e.good)
    status = Status(o.key, o.title, o.target, good, len(inside))
    if not inside:
        return status
    budget = (1 - o.target) * len(inside)
    for span, threshold in BURN_RULES:
        bad = sum(1 for e in inside if not e.good and now - span < e.at)
        if not bad:
            continue
        consumed = bad / budget if budget > 0 else math.inf
        if consumed >= threshold:
            status.alerts.append(Alert(o.key, span, consumed, threshold))
    return status
