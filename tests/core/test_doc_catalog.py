"""文書の表（#112）：32 本の標準の文書を、どの行も「ある・まだ・要らない」のどれかで埋める。"""

from pathlib import Path

import pytest

from application_creator.core.doc_catalog import CATALOG, HEADER, validate_catalog


def table(rows: dict[str, str]) -> str:
    """表の md。rows は 文書の名前 → 場所。書いていない文書は行ごと抜く。"""
    lines = [HEADER, "|---|---|---|---|---|"]
    present = [d for d in CATALOG if d.name in rows]
    lines += [f"| {d.section} | {d.name} | {d.what} | {d.standard} | {rows[d.name]} |" for d in present]
    return "# 文書\n\n" + "\n".join(lines) + "\n"


def write(root: Path, rows: dict[str, str]) -> Path:
    path = root / "docs" / "documents.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(table(rows), encoding="utf-8")
    return path


def all_later() -> dict[str, str]:
    return {d.name: "まだ：#1" for d in CATALOG}


def test_there_are_32_documents_with_unique_names_and_keys() -> None:
    assert len(CATALOG) == 32
    assert len({d.name for d in CATALOG}) == 32
    assert len({d.key for d in CATALOG}) == 32


def test_the_sections_follow_the_textbook_creator_table() -> None:
    sections = list(dict.fromkeys(d.section for d in CATALOG))
    assert sections == ["製品と要件", "アーキテクチャ", "詳細設計", "品質の確かめ", "運用", "利用者向け", "開発"]


def test_a_table_where_every_row_is_later_passes(tmp_path: Path) -> None:
    assert validate_catalog(write(tmp_path, all_later())) == []


def test_a_link_to_an_existing_file_passes(tmp_path: Path) -> None:
    rows = all_later() | {"製品の目的": "[要件定義書](requirements.md#purpose)"}
    path = write(tmp_path, rows)
    (path.parent / "requirements.md").write_text("# 要件\n", encoding="utf-8")
    assert validate_catalog(path) == []


def test_a_link_to_a_missing_file_fails(tmp_path: Path) -> None:
    rows = all_later() | {"製品の目的": "[要件定義書](nothing.md)"}
    assert any("nothing.md" in p for p in validate_catalog(write(tmp_path, rows)))


def test_a_web_link_is_not_looked_up(tmp_path: Path) -> None:
    rows = all_later() | {"README": "[README](https://github.com/o/r/blob/main/README.md)"}
    assert validate_catalog(write(tmp_path, rows)) == []


def test_a_link_and_later_together_pass(tmp_path: Path) -> None:
    rows = all_later() | {"配置": "[基本設計書](basic-design.md)・まだ：#12"}
    path = write(tmp_path, rows)
    (path.parent / "basic-design.md").write_text("# 基本設計\n", encoding="utf-8")
    assert validate_catalog(path) == []


def test_not_needed_needs_a_reason(tmp_path: Path) -> None:
    ok = write(tmp_path, all_later() | {"入口ごと": "要らない：入口は画面だけ"})
    assert validate_catalog(ok) == []
    bad = write(tmp_path, all_later() | {"入口ごと": "要らない："})
    assert any("入口ごと" in p for p in validate_catalog(bad))


@pytest.mark.parametrize("cell", ["", "あとで", "まだ", "まだ：#", "TBD"])
def test_a_cell_that_is_none_of_the_three_fails(tmp_path: Path, cell: str) -> None:
    rows = all_later() | {"用語集": cell}
    assert any("用語集" in p for p in validate_catalog(write(tmp_path, rows)))


def test_a_missing_row_fails(tmp_path: Path) -> None:
    rows = all_later()
    del rows["監視の目標"]
    assert any("監視の目標" in p for p in validate_catalog(write(tmp_path, rows)))


def test_an_unknown_row_fails(tmp_path: Path) -> None:
    path = write(tmp_path, all_later())
    text = path.read_text(encoding="utf-8") + "| 運用 | 謎の文書 | ― | ― | まだ：#1 |\n"
    path.write_text(text, encoding="utf-8")
    assert any("謎の文書" in p for p in validate_catalog(path))


def test_a_file_without_the_table_fails(tmp_path: Path) -> None:
    path = tmp_path / "documents.md"
    path.write_text("# 文書\n\n表がない\n", encoding="utf-8")
    assert validate_catalog(path) != []


def test_a_missing_file_fails(tmp_path: Path) -> None:
    assert validate_catalog(tmp_path / "documents.md") != []
