"""作り物の役：Claude を呼ばずに、決まった書き込みとコマンドを順に行う。"""

from pathlib import Path

from baton.agent.fake import run_fake
from baton.core.models import FakeAction


def test_write_and_bash_are_done_in_order(tmp_path: Path) -> None:
    script = [
        FakeAction(kind="write", path="src/a.py", content="x = 1\n"),
        FakeAction(kind="bash", command="cat src/a.py"),
    ]
    outcomes = run_fake(script, tmp_path)
    assert [o.ok for o in outcomes] == [True, True]
    assert (tmp_path / "src/a.py").read_text() == "x = 1\n"
    assert outcomes[1].output.strip() == "x = 1"


def test_failure_is_recorded_and_the_rest_continues(tmp_path: Path) -> None:
    script = [
        FakeAction(kind="bash", command="exit 3"),
        FakeAction(kind="write", path="b.txt", content="b"),
    ]
    outcomes = run_fake(script, tmp_path)
    assert outcomes[0].ok is False
    assert "3" in (outcomes[0].error or "")
    assert outcomes[1].ok is True


def test_write_error_is_recorded(tmp_path: Path) -> None:
    (tmp_path / "ro").mkdir()
    (tmp_path / "ro").chmod(0o500)
    try:
        outcomes = run_fake([FakeAction(kind="write", path="ro/x.txt", content="x")], tmp_path)
    finally:
        (tmp_path / "ro").chmod(0o700)
    # root で動くときは権限で止まらないので、どちらでも結果が記録されていることだけを見る
    assert len(outcomes) == 1
    assert outcomes[0].ok or outcomes[0].error
