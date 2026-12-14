"""憲章（#237）：約束の正本と、人の文書と、プロダクトに置くものが揃っている。"""

from pathlib import Path

from buildia.core.charter import RULE_IDS, RULES, render_charter

DOC = Path(__file__).resolve().parents[2] / "docs" / "charter.md"


def test_ids_are_unique_and_in_order() -> None:
    assert list(RULE_IDS) == [f"C{i}" for i in range(1, len(RULES) + 1)]


def test_the_human_document_lists_every_rule() -> None:
    text = DOC.read_text(encoding="utf-8")
    for r in RULES:
        assert f"| {r.id} | {r.title} |" in text, f"docs/charter.md の表に {r.id} {r.title} が無い"


def test_the_product_copy_has_every_rule() -> None:
    text = render_charter()
    for r in RULES:
        assert f"## {r.id} {r.title}" in text
        assert r.body in text
