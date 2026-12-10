"""Application Creator 自身の文書の表（#112）：32 本のどれも「ある・まだ・要らない」で埋まっている。"""

from pathlib import Path

from application_creator.core.doc_catalog import validate_catalog

DOCUMENTS = Path(__file__).resolve().parent.parent / "docs" / "documents.md"


def test_our_own_document_table_is_complete() -> None:
    assert validate_catalog(DOCUMENTS) == []
