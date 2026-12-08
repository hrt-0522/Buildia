"""作り物の役：Claude を呼ばずに、決まった書き込みとコマンドを順に行う。"""

from pathlib import Path

from application_creator.agent.fake import run_fake
from application_creator.core.models import FakeAction


def test_write_and_bash_are_done_in_order(tmp_path: Path) -> None:
    script = [
        FakeAction(kind="write", path="src/a.py", content="x = 1\n"),
        FakeAction(kind="bash", command="cat src/a.py"),
    ]
    outcomes = run_fake(script, tmp_path).outcomes
    assert [o.ok for o in outcomes] == [True, True]
    assert (tmp_path / "src/a.py").read_text() == "x = 1\n"
    assert outcomes[1].output.strip() == "x = 1"


def test_failure_is_recorded_and_the_rest_continues(tmp_path: Path) -> None:
    script = [
        FakeAction(kind="bash", command="exit 3"),
        FakeAction(kind="write", path="b.txt", content="b"),
    ]
    outcomes = run_fake(script, tmp_path).outcomes
    assert outcomes[0].ok is False
    assert "3" in (outcomes[0].error or "")
    assert outcomes[1].ok is True


def test_write_error_is_recorded(tmp_path: Path) -> None:
    (tmp_path / "ro").mkdir()
    (tmp_path / "ro").chmod(0o500)
    try:
        outcomes = run_fake([FakeAction(kind="write", path="ro/x.txt", content="x")], tmp_path).outcomes
    finally:
        (tmp_path / "ro").chmod(0o700)
    # root で動くときは権限で止まらないので、どちらでも結果が記録されていることだけを見る
    assert len(outcomes) == 1
    assert outcomes[0].ok or outcomes[0].error


def test_rate_limit_stops_the_script_until_the_given_attempt(tmp_path: Path) -> None:
    script = [
        FakeAction(kind="rate_limit", resets_in_s=5, until_attempt=1),
        FakeAction(kind="write", path="a.txt", content="a"),
    ]
    first = run_fake(script, tmp_path, attempt=1)
    assert first.rate_limited is True
    assert first.resets_in_s == 5
    assert not (tmp_path / "a.txt").exists()
    second = run_fake(script, tmp_path, attempt=2)
    assert second.rate_limited is False
    assert (tmp_path / "a.txt").exists()


def test_sleep_only_runs_until_the_given_attempt(tmp_path: Path) -> None:
    script = [FakeAction(kind="sleep", seconds=60, until_attempt=1)]
    outcomes = run_fake(script, tmp_path, attempt=2).outcomes
    assert outcomes[0].ok is True
    assert outcomes[0].output == "飛ばした"


def test_from_attempt_skips_earlier_runs(tmp_path: Path) -> None:
    script = [FakeAction(kind="write", path="a.txt", content="新しい", from_attempt=2)]
    assert run_fake(script, tmp_path, attempt=1).outcomes[0].output == "飛ばした"
    assert not (tmp_path / "a.txt").exists()
    run_fake(script, tmp_path, attempt=2)
    assert (tmp_path / "a.txt").read_text() == "新しい"


def test_memory_peak_is_read_from_the_cgroup(tmp_path: Path) -> None:
    from application_creator.agent.__main__ import memory_peak_mb  # noqa: PLC0415

    (tmp_path / "memory.peak").write_text(str(256 * 1024 * 1024))
    assert memory_peak_mb(tmp_path) == 256.0
    assert memory_peak_mb(tmp_path / "無い") is None


def test_output_gives_structured_output(tmp_path: Path) -> None:
    run = run_fake([FakeAction(kind="output", content='{"findings": []}')], tmp_path)
    assert run.structured == {"findings": []}
