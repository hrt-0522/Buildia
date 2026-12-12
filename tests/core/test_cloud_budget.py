"""クラウドのセッションを起こす回数の柵（M19 #199、ADR 0060）。"""

from pathlib import Path

from buildia.core.cloud_budget import FireBudget


def test_ten_fires_per_hour_then_wait_until_the_oldest_ages_out() -> None:
    budget = FireBudget(per_hour=10)
    for i in range(10):
        assert budget.take(now=1000.0 + i) is None
    assert budget.take(now=1100.0) == 1000.0 + 3600  # 11 回めは、いちばん古い 1 回が 1 時間を過ぎるまで待つ
    assert budget.take(now=4600.0) is None


def test_the_budget_survives_a_runner_restart(tmp_path: Path) -> None:
    path = tmp_path / "cloud-fires.json"
    first = FireBudget(per_hour=2, path=path)
    assert first.take(now=10.0) is None
    assert first.take(now=20.0) is None
    again = FireBudget(per_hour=2, path=path)
    assert again.take(now=30.0) == 3610.0


def test_a_broken_file_starts_empty(tmp_path: Path) -> None:
    path = tmp_path / "cloud-fires.json"
    path.write_text("not json")
    assert FireBudget(per_hour=1, path=path).take(now=5.0) is None
