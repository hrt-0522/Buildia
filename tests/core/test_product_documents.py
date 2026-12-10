"""プロダクトの文書の表（#112）：設計書の 12 種類を 32 本の標準の文書の表に載せ、抜けを止める。"""

import re
from importlib.resources import files
from pathlib import Path

from application_creator.core.design_docs import (
    COVERED_BY,
    DESIGN_DOCS,
    PRODUCT_DOCUMENTS,
    by_key,
    validate_design_set,
)
from application_creator.core.doc_catalog import CATALOG, catalog_cells, validate_catalog

from .test_design_docs import documents_template, write_full_set


def write_product(root: Path) -> Path:
    """ひな形の 1 組。表の「まだ：#番号」は、本物の Issue の番号に置き換えた形（ランナーが起票したあと）。"""
    write_full_set(root)
    return root / PRODUCT_DOCUMENTS


def test_every_product_wide_design_doc_is_on_the_catalog() -> None:
    covered = {key for keys in COVERED_BY.values() for key in keys}
    assert {d.key for d in DESIGN_DOCS if d.per != "task"} <= covered


def test_the_mapping_uses_only_known_keys() -> None:
    assert set(COVERED_BY) <= {d.key for d in CATALOG}
    assert {k for keys in COVERED_BY.values() for k in keys} <= {d.key for d in DESIGN_DOCS}


def test_the_documents_skill_exists() -> None:
    text = (files("application_creator.skills") / "documents" / "SKILL.md").read_text(encoding="utf-8")
    assert "name: documents" in text
    assert "template.md" in text


def test_the_template_has_every_catalog_row_and_links_the_design_docs(tmp_path: Path) -> None:
    path = write_product(tmp_path)
    assert validate_catalog(path) == []
    cells = catalog_cells(path)
    for doc in CATALOG:
        for key in COVERED_BY.get(doc.key, ()):
            target = by_key(key).path.removeprefix("docs/") if by_key(key).per == "product" else "design/adr/"
            assert target in cells[doc.name], doc.name


def test_the_template_leaves_unwritten_rows_as_later() -> None:
    rows = [line for line in documents_template().splitlines() if line.startswith("| ")]
    later = [row for row in rows if re.search(r"まだ：#番号", row)]
    assert len(later) == len([d for d in CATALOG if d.key not in COVERED_BY and d.key != "doc-rules"])


def test_a_product_with_the_template_filled_passes(tmp_path: Path) -> None:
    write_product(tmp_path)
    assert validate_design_set(tmp_path) == []


def test_the_raw_template_fails_until_the_issues_are_numbered(tmp_path: Path) -> None:
    write_full_set(tmp_path)
    (tmp_path / PRODUCT_DOCUMENTS).write_text(documents_template(), encoding="utf-8")
    assert any("まだ：#番号" in p for p in validate_design_set(tmp_path))


def test_a_missing_table_fails(tmp_path: Path) -> None:
    write_full_set(tmp_path)
    (tmp_path / PRODUCT_DOCUMENTS).unlink()
    assert any(PRODUCT_DOCUMENTS in p or "documents.md" in p for p in validate_design_set(tmp_path))


def test_a_design_doc_dropped_from_its_row_fails(tmp_path: Path) -> None:
    path = write_product(tmp_path)
    text = path.read_text(encoding="utf-8").replace("(design/06-sequence.md)", "(design/01-basic-design.md)")
    path.write_text(text, encoding="utf-8")
    assert any("06-sequence.md" in p for p in validate_design_set(tmp_path))
