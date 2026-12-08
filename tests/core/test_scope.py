"""差分の範囲の検査（基本設計書 6 節の「差分の側」）。"""

from application_creator.core.scope import out_of_scope

IMPLEMENTER_WRITABLE = ["src/*"]
IMPLEMENTER_PROTECTED = ["tests", ".github", "docs/baton"]


def test_files_inside_writable_are_in_scope() -> None:
    assert out_of_scope(["src/app.py", "src/pkg/mod.py"], IMPLEMENTER_WRITABLE, IMPLEMENTER_PROTECTED) == []


def test_files_outside_writable_are_reported() -> None:
    changed = ["src/app.py", "README.md", "pyproject.toml"]
    assert out_of_scope(changed, IMPLEMENTER_WRITABLE, IMPLEMENTER_PROTECTED) == ["README.md", "pyproject.toml"]


def test_protected_wins_over_writable() -> None:
    """書いてよい場所に入っていても、守る場所の中なら範囲の外。"""
    assert out_of_scope([".github/workflows/ci.yml"], ["*"], [".github"]) == [".github/workflows/ci.yml"]


def test_protected_matches_whole_folder_not_prefix_of_name() -> None:
    """tests を守っても、tests_data のような別の名前は巻き込まない。"""
    assert out_of_scope(["tests_data/x.json"], ["*"], ["tests"]) == []
    assert out_of_scope(["tests/x.py"], ["*"], ["tests"]) == ["tests/x.py"]


def test_git_metadata_is_always_out_of_scope() -> None:
    assert out_of_scope([".git", ".git/config"], ["*"], []) == [".git", ".git/config"]


def test_result_is_sorted_and_unique() -> None:
    assert out_of_scope(["b.txt", "a.txt", "b.txt"], ["src/*"], []) == ["a.txt", "b.txt"]
