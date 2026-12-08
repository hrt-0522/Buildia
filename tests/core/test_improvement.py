"""改善項目の入口（基本設計書 11 節）：Issue の中の CI の実行の印と、入口での仕分け。"""

from application_creator.core.fingerprint import fingerprint
from application_creator.core.improvement import KnownItem, improvement_ids, run_id_of, triage

E2E_LOG = "FAILED tests/e2e/test_cli.py::test_toc - AssertionError\n"
EMU_LOG = "botocore: operation PutBucketLifecycle is scaffolded but not implemented in this emulator\n"


def test_the_run_marker_is_read_from_the_issue_body() -> None:
    assert run_id_of("E2E が落ちた\n\n<!-- baton-run: 123456 -->\n") == 123456
    assert run_id_of("人が書いた Issue") is None


def test_emulator_unsupported_never_becomes_a_code_fix() -> None:
    verdict, related = triage(fingerprint("ci", EMU_LOG), [])
    assert (verdict, related) == ("emulator_unsupported", None)


def test_a_new_failure_becomes_an_improvement() -> None:
    assert triage(fingerprint("ci", E2E_LOG), []) == ("new", None)


def test_the_same_failure_as_an_open_item_is_linked_not_filed_again() -> None:
    fp = fingerprint("ci", E2E_LOG)
    known = [KnownItem(issue=5, fingerprint=fp.id, done=False)]
    assert triage(fingerprint("ci", E2E_LOG), known) == ("duplicate", 5)


def test_a_failure_that_comes_back_after_a_fix_waits_for_a_person() -> None:
    fp = fingerprint("ci", E2E_LOG)
    known = [KnownItem(issue=5, fingerprint=fp.id, done=True)]
    assert triage(fingerprint("ci", E2E_LOG), known) == ("repeat", 5)


def test_an_open_item_wins_over_a_done_one() -> None:
    fp = fingerprint("ci", E2E_LOG)
    known = [KnownItem(issue=5, fingerprint=fp.id, done=True), KnownItem(issue=9, fingerprint=fp.id, done=False)]
    assert triage(fingerprint("ci", E2E_LOG), known) == ("duplicate", 9)


def test_improvement_ids_count_up_from_the_ones_taken() -> None:
    ids = improvement_ids({"F001", "K001", "K002", "I001"})
    assert next(ids) == "K003"
    assert next(ids) == "K004"
