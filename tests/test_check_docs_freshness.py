"""文書の鮮度（#112）：コードを変えた PR は、対応する文書も直す。直さないなら PR の本文に理由を書く。"""

import check_docs_freshness as fresh
import pytest

Change = tuple[str, str]


def problems(changes: list[Change], body: str = "") -> list[str]:
    return fresh.problems(changes, body)


def test_code_change_with_a_doc_change_passes() -> None:
    assert problems([("M", "src/application_creator/runner/loop.py"), ("M", "docs/basic-design.md")]) == []


def test_code_change_without_a_doc_change_fails() -> None:
    assert problems([("M", "src/application_creator/runner/loop.py")]) != []


def test_a_reason_in_the_body_lets_it_pass() -> None:
    body = "何かを直した\n\n文書の変更なし：内部の名前を変えただけ\n"
    assert problems([("M", "src/application_creator/runner/loop.py")], body) == []


def test_an_empty_reason_does_not_count() -> None:
    assert problems([("M", "src/application_creator/runner/loop.py")], "文書の変更なし：\n") != []


def test_adding_a_module_needs_the_basic_design() -> None:
    changes = [("A", "src/application_creator/core/new.py"), ("M", "docs/requirements.md")]
    assert any("docs/basic-design.md" in p for p in problems(changes))
    assert problems([*changes, ("M", "docs/basic-design.md")]) == []


def test_tests_only_need_nothing() -> None:
    assert problems([("M", "tests/core/test_flow.py"), ("A", "tests/helpers.py")]) == []


@pytest.mark.parametrize("path", ["ui/src/App.tsx", "src/application_creator/server/static/index.js"])
def test_screen_changes_need_a_doc(path: str) -> None:
    assert problems([("M", path)]) != []


@pytest.mark.parametrize("path", [".github/workflows/ci.yml", "tools/build_docs.py"])
def test_development_rule_changes_need_claude_md_or_the_document_table(path: str) -> None:
    assert problems([("M", path)]) != []
    assert problems([("M", path), ("M", "CLAUDE.md")]) == []
    assert problems([("M", path), ("M", "docs/documents.md")]) == []


def test_role_instructions_count_as_behaviour() -> None:
    assert problems([("M", "src/application_creator/roles/implementer.md")]) != []


def test_a_rename_counts_as_adding() -> None:
    changes = [("R100", "src/application_creator/core/old.py\tsrc/application_creator/core/new.py")]
    assert any("docs/basic-design.md" in p for p in problems(changes))
