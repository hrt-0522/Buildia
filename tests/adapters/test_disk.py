"""ディスクの空きが少なければ、始めない（M5 の 5 回目の Mac の確かめで、Mac のディスクがいっぱいになった）。"""

from application_creator.adapters.containers import disk_problem


def test_enough_space_is_fine() -> None:
    assert disk_problem(host_free_mb=20_000, vm_free_mb=20_000) is None


def test_a_full_mac_is_reported_in_plain_words() -> None:
    problem = disk_problem(host_free_mb=900, vm_free_mb=20_000)
    assert problem is not None
    assert "Mac のディスク" in problem
    assert "900" in problem


def test_a_full_vm_is_reported() -> None:
    problem = disk_problem(host_free_mb=20_000, vm_free_mb=1_000)
    assert problem is not None
    assert "Colima" in problem


def test_an_unknown_vm_size_is_not_a_reason_to_stop() -> None:
    assert disk_problem(host_free_mb=20_000, vm_free_mb=None) is None
