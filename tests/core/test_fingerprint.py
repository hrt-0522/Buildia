"""フィンガープリント（基本設計書 11.2 節）：失敗を、種類と、正規化した中身のハッシュにする。"""

from pathlib import Path

from application_creator.core.fingerprint import fingerprint

PYTEST = """
============================= test session starts ==============================
collected 3 items
tests/test_calc.py .F.                                                   [100%]
=================================== FAILURES ===================================
____________________________ test_add_negative ____________________________
    def test_add_negative():
>       assert add(-1, -2) == -3
E       assert 1 == -3
tests/test_calc.py:12: AssertionError
=========================== short test summary info ============================
FAILED tests/test_calc.py::test_add_negative - AssertionError: assert 1 == -3
========================= 1 failed, 2 passed in 0.04s ==========================
"""


def test_pytest_failures_by_test_and_error_type() -> None:
    f = fingerprint("ci", PYTEST)
    assert f.kind == "test"
    assert f.signature == ["tests/test_calc.py::test_add_negative AssertionError"]


def test_same_failure_with_different_numbers_and_times_is_the_same() -> None:
    other = PYTEST.replace("assert 1 == -3", "assert 7 == -3").replace("0.04s", "1.93s").replace(":12:", ":40:")
    assert fingerprint("ci", PYTEST).id == fingerprint("ci", other).id


def test_a_different_test_is_a_different_failure() -> None:
    other = PYTEST.replace("test_add_negative", "test_add_zero")
    assert fingerprint("ci", PYTEST).id != fingerprint("ci", other).id


def test_lint_and_type_errors() -> None:
    ruff = (
        "src/calc.py:10:5: E501 Line too long (130 > 120)\n"
        "src/calc.py:3:1: F401 `os` imported but unused\n"
        "Found 2 errors.\n"
    )
    assert fingerprint("ci", ruff).kind == "lint"
    assert fingerprint("ci", ruff).signature == ["src/calc.py E501", "src/calc.py F401"]
    error = 'src/calc.py:4: error: Incompatible return value type (got "str", expected "int")  [return-value]'
    mypy = error + "\nFound 1 error in 1 file\n"
    assert fingerprint("ci", mypy).kind == "type"
    assert fingerprint("ci", mypy).signature == ["src/calc.py return-value"]


def test_emulator_unsupported_is_its_own_kind() -> None:
    log = (
        "botocore.exceptions.ClientError: An error occurred (NotImplemented) when calling the ListConnectorEntities "
        "operation: operation ListConnectorEntities is scaffolded but not implemented in this emulator\n"
    )
    f = fingerprint("ci", log)
    assert f.kind == "emulator_unsupported"
    assert f.signature == ["ListConnectorEntities"]


def test_anything_else_uses_the_normalised_tail() -> None:
    a = fingerprint(
        "agent_error", "2026-11-16T02:00:00 run A-20261116-0042 failed at /tmp/tmpab12cd/x.py: boom 0x7ffde4\n"
    )
    b = fingerprint(
        "agent_error", "2026-11-17T09:13:55 run A-20261117-0007 failed at /tmp/tmpzz99yy/x.py: boom 0x1234ab\n"
    )
    assert a.kind == "agent_error"
    assert a.id == b.id
    assert fingerprint("agent_error", "something else entirely").id != a.id


DATA = Path(__file__).parent / "data"


def test_github_actions_logs_with_timestamps_are_recognised() -> None:
    """Actions のジョブのログは、行の頭に時刻が付く。それでもテストの失敗と分かり、同じ失敗は同じ ID になる。

    Mac での M4 の確かめで、同じ間違いの CI のログ 2 つが、別のフィンガープリントになった（後片付けの行で比べていた）。
    """
    first = fingerprint("ci", (DATA / "actions-log-2.txt").read_text(encoding="utf-8"))
    second = fingerprint("ci", (DATA / "actions-log-3.txt").read_text(encoding="utf-8"))
    assert first.kind == "test"
    assert first.signature == ["tests/test_sub.py::test_sub assert"]
    assert first.id == second.id


def test_uuids_and_runner_temp_paths_do_not_change_the_id() -> None:
    """テスト以外の失敗（後片付けの行で比べる）でも、Actions の一時フォルダの UUID で ID が変わらない。"""
    line = "Temporarily overriding HOME='/home/runner/work/_temp/{}' before making changes\nError: boom\n"
    a = line.format("3f2b9c1e-8a4d-4e2f-9b7c-1d2e3f4a5b6c")
    b = line.format("a1b2c3d4-0e0f-4a1b-8c2d-9e8f7a6b5c4d")
    assert fingerprint("ci", a).id == fingerprint("ci", b).id


def test_random_temporary_names_do_not_change_the_fingerprint() -> None:
    """M7 の Mac の確かめ：pytest のキャッシュの一時ファイルの名前が毎回違い、同じ失敗が「違う失敗」になっていた。"""

    def log(name: str) -> str:
        return (
            "PytestCacheWarning: could not create cache path /work/.pytest_cache/v/cache/nodeids: "
            f"[Errno 30] Read-only file system: '/work/pytest-cache-files-{name}'\n44 passed, 2 warnings in 0.17s\n"
        )

    assert fingerprint("tests_passed", log("c4h9oema")).id == fingerprint("tests_passed", log("fxycpbrr")).id
    assert fingerprint("x", "open /work/tmpab12cd_x failed").id == fingerprint("x", "open /work/tmpzz9_k3pq failed").id
