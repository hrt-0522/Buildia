"""SLO の計算（docs/slo.md、#114）：指標ごとの良い・悪いの数え方と、予算の減り方の知らせ。"""

import math

import pytest

from application_creator.core import slo

DAY = 86400.0
NOW = 100 * DAY


def test_the_five_objectives_are_fixed() -> None:
    assert [o.key for o in slo.OBJECTIVES] == ["fleet_up", "recovery", "intake", "merge_on_green", "fresh_deploy"]
    assert slo.objective("merge_on_green").target == 1.0
    assert slo.objective("fresh_deploy").target == 0.95


def test_fleet_minutes_count_gaps_but_not_planned_stops() -> None:
    start = NOW - 10 * 60
    beats = [start + 30 * i for i in range(4)]  # 最初の 2 分は動いている
    beats += [start + 6 * 60 + 30 * i for i in range(2)]  # 2〜6 分は止まっていた（予定外）、6〜7 分は動く
    stops = [start + 7 * 60 + 50]  # 7 分台の終わりに止めるスイッチ。そこからは数えない
    events = slo.fleet_minutes(beats, stops, now=NOW)
    good = [e for e in events if e.good]
    bad = [e for e in events if not e.good]
    assert len(good) == 3
    assert len(bad) == 4


def test_threshold_events() -> None:
    events = slo.within([(NOW - 10, 60.0), (NOW - 5, 500.0)], limit_s=120)
    assert [e.good for e in events] == [True, False]


def test_fresh_deploy_waits_for_the_deadline() -> None:
    merges = [NOW - 3 * DAY, NOW - 2 * DAY, NOW - 3600]
    starts = [(NOW - 3 * DAY + 3600, NOW - 3 * DAY)]  # 1 つめは 1 時間で動いた。2 つめは動かないまま 24 時間すぎた
    events = slo.fresh_deploy(merges, starts, now=NOW)
    assert [e.good for e in events] == [True, False]  # 3 つめはまだ期限の前なので数えない


def test_compliance_and_budget() -> None:
    o = slo.objective("intake")
    events = [slo.Event(NOW - i * 60, good=i != 5) for i in range(200)]
    status = slo.evaluate(o, events, now=NOW)
    assert status.total == 200
    assert status.good == 199
    assert status.ratio == pytest.approx(0.995)
    assert status.met
    assert status.budget_left == pytest.approx(1 - 1 / 2)  # 予算は 200 × 1% = 2 件。1 件使った


def test_no_events_means_no_verdict() -> None:
    status = slo.evaluate(slo.objective("recovery"), [], now=NOW)
    assert status.ratio is None
    assert status.met is None
    assert status.alerts == []


def test_a_fast_burn_rings_the_one_hour_alert() -> None:
    o = slo.objective("fleet_up")
    old = [slo.Event(NOW - DAY - i * 60, good=True) for i in range(1000)]
    burst = [slo.Event(NOW - i * 60, good=False) for i in range(1, 30)]  # 直近 30 分ずっと止まっている
    status = slo.evaluate(o, old + burst, now=NOW)
    assert [a.window_s for a in status.alerts] == [3600, 6 * 3600]
    assert status.alerts[0].consumed >= 0.02


def test_a_slow_burn_rings_only_the_six_hour_alert() -> None:
    o = slo.objective("intake")
    events = [slo.Event(NOW - i * 600, good=True) for i in range(4000)]
    events += [slo.Event(NOW - 2 * 3600 - i * 1200, good=False) for i in range(3)]  # 2 時間より前に 3 件
    status = slo.evaluate(o, events, now=NOW)
    assert [a.window_s for a in status.alerts] == [6 * 3600]


def test_one_bad_merge_always_rings() -> None:
    o = slo.objective("merge_on_green")
    events = [slo.Event(NOW - 60, good=False), slo.Event(NOW - 120, good=True)]
    status = slo.evaluate(o, events, now=NOW)
    assert status.met is False
    assert status.alerts
    assert math.isinf(status.alerts[0].consumed)


def test_old_events_fall_out_of_the_window() -> None:
    o = slo.objective("intake")
    status = slo.evaluate(o, [slo.Event(NOW - 29 * DAY, good=False)], now=NOW)
    assert status.total == 0


def test_time_the_mac_slept_is_not_counted() -> None:
    start = NOW - 10 * 60
    beats = [start, start + 30, start + 8 * 60, start + 8 * 60 + 30, start + 9 * 60]
    events = slo.fleet_minutes(beats, [], now=NOW, slept=[(start + 30, start + 8 * 60)])
    assert all(e.good for e in events)
    assert len(events) == 3
