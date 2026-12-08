"""失敗の記録（画面の「失敗」のため）：ランナーが失敗を決めるたびに、フィンガープリントと知らせを残す。"""

from pathlib import Path

from application_creator.adapters.state import StateStore


def test_failures_are_kept_in_order(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    store.add_failure("T1", "impl", "ci", "aaaaaaaaaaaaaaaa", "落ちた 1", at=10.0)
    store.add_failure("T1", "impl", "ci", "aaaaaaaaaaaaaaaa", "落ちた 2", at=20.0)
    rows = store.failures()
    assert [(r.task_id, r.node, r.kind, r.fingerprint, r.detail, r.at) for r in rows] == [
        ("T1", "impl", "ci", "aaaaaaaaaaaaaaaa", "落ちた 1", 10.0),
        ("T1", "impl", "ci", "aaaaaaaaaaaaaaaa", "落ちた 2", 20.0),
    ]
