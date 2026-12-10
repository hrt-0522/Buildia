"""取り込んだリポジトリの文書の表（M16、#118）：Textbook Creator のように、32 本の文書の表を docs/README.md に
持つリポジトリも、同じ文書の型の検査を、読むだけで通る。

表の写しは tests/fixtures/textbook_creator_docs/README.md（Textbook Creator の表だけ）。本物の Textbook Creator は、
環境変数 APPLICATION_CREATOR_TEXTBOOK_CREATOR にその clone の場所を入れたときだけ確かめる（tools/try_documents.py）。
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from application_creator.core.design_docs import documents_table, validate_documents
from application_creator.core.doc_catalog import LINK
from application_creator.core.feature import PROJECT_FILE
from application_creator.core.validators import validate
from tests.helpers import write_foundation

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "textbook_creator_docs" / "README.md"
ROOT = Path(__file__).resolve().parent.parent.parent


def adopted(root: Path) -> Path:
    """表の写しを docs/README.md に置き、リンク先のファイルを空で作る（表だけを写したので）。"""
    docs = root / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURE, docs / "README.md")
    for target in LINK.findall(FIXTURE.read_text(encoding="utf-8")):
        if target.startswith(("https://", "http://")):
            continue
        path = docs / target.split("#", 1)[0]
        if target.endswith("/"):
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
    return docs / "README.md"


def test_the_table_is_found_in_docs_readme(tmp_path: Path) -> None:
    table = adopted(tmp_path)
    assert documents_table(tmp_path) == table


def test_textbook_creator_passes_the_document_check_as_it_is(tmp_path: Path) -> None:
    adopted(tmp_path)
    assert validate_documents(tmp_path) == []


def test_a_missing_row_is_still_caught(tmp_path: Path) -> None:
    table = adopted(tmp_path)
    lines = [line for line in table.read_text(encoding="utf-8").splitlines() if "| 用語集 |" not in line]
    table.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert any("用語集" in p for p in validate_documents(tmp_path))


def test_a_broken_link_is_still_caught(tmp_path: Path) -> None:
    adopted(tmp_path)
    (tmp_path / "docs" / "architecture" / "glossary.md").unlink()
    assert any("glossary.md" in p for p in validate_documents(tmp_path))


def test_documents_md_comes_first(tmp_path: Path) -> None:
    adopted(tmp_path)
    (tmp_path / "docs" / "documents.md").write_text("# 表\n\n" + "| 区分 | 文書 | 書くこと | 型 | 場所 |\n|---|\n")
    assert documents_table(tmp_path) == tmp_path / "docs" / "documents.md"


def test_a_readme_without_the_table_is_not_a_table(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "README.md").write_text("# ふつうの説明\n", encoding="utf-8")
    assert documents_table(tmp_path) is None
    assert validate_documents(tmp_path) != []


def test_the_adoption_check_reads_the_table_when_there_is_one(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    (tmp_path / ".baton").mkdir(exist_ok=True)
    (tmp_path / ".baton" / "Dockerfile").write_text("FROM x\n", encoding="utf-8")
    assert validate("adopted_project", tmp_path, PROJECT_FILE) == []
    table = adopted(tmp_path)
    assert validate("adopted_project", tmp_path, PROJECT_FILE) == []
    table.write_text(table.read_text(encoding="utf-8").replace("| 用語集 |", "| 言葉 |"), encoding="utf-8")
    assert any("用語集" in p for p in validate("adopted_project", tmp_path, PROJECT_FILE))


def test_the_try_tool_reports_the_problems(tmp_path: Path) -> None:
    adopted(tmp_path)
    out = tmp_path / "out.json"
    done = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "try_documents.py"), str(tmp_path), "--out", str(out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert '"problems": []' in out.read_text(encoding="utf-8")


@pytest.mark.skipif(
    not os.environ.get("APPLICATION_CREATOR_TEXTBOOK_CREATOR"), reason="Textbook Creator の clone の場所が無い"
)
def test_the_real_textbook_creator_passes() -> None:
    root = Path(os.environ["APPLICATION_CREATOR_TEXTBOOK_CREATOR"])
    assert validate_documents(root) == []
