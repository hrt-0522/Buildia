"""設計書の枠組み（#96）：全プロダクトで同じ 12 種類、1 種類に 1 スキル、形はプログラムが検査する。"""

from importlib.resources import files
from pathlib import Path

import pytest

from application_creator.core.design_docs import (
    ADR_DIR,
    DESIGN_DOCS,
    PRODUCT_DOCUMENTS,
    DesignDoc,
    by_key,
    headings_of,
    parse_front_matter,
    task_design_path,
    validate_design_set,
    validate_task_design,
)

TASK = "F001-T001"


def template(doc: DesignDoc) -> str:
    return (files("application_creator.skills") / doc.key / "template.md").read_text(encoding="utf-8")


def skill(doc: DesignDoc) -> str:
    return (files("application_creator.skills") / doc.key / "SKILL.md").read_text(encoding="utf-8")


def documents_template() -> str:
    return (files("application_creator.skills") / "documents" / "template.md").read_text(encoding="utf-8")


def write_full_set(root: Path) -> None:
    """ひな形をそのまま写した 1 組（プロダクト 1 つ分と、タスク 1 つ分）。表のまだの行には番号を入れる。"""
    (root / "docs").mkdir(parents=True, exist_ok=True)
    (root / PRODUCT_DOCUMENTS).write_text(documents_template().replace("まだ：#番号", "まだ：#1"), encoding="utf-8")
    for doc in DESIGN_DOCS:
        rel = {"task": task_design_path(TASK), "decision": f"{ADR_DIR}/0001-first-decision.md"}.get(doc.per, doc.path)
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(template(doc), encoding="utf-8")


def test_there_are_twelve_kinds_numbered_in_order() -> None:
    assert [d.number for d in DESIGN_DOCS] == list(range(1, 13))
    assert len({d.key for d in DESIGN_DOCS}) == 12


@pytest.mark.parametrize("doc", DESIGN_DOCS, ids=lambda d: d.key)
def test_each_kind_has_a_skill_and_a_template(doc: DesignDoc) -> None:
    text = skill(doc)
    meta = parse_front_matter(text)
    assert meta.get("name") == doc.key
    assert meta.get("description")
    assert "template.md" in text


@pytest.mark.parametrize("doc", DESIGN_DOCS, ids=lambda d: d.key)
def test_the_template_has_the_required_headings_in_order(doc: DesignDoc) -> None:
    text = template(doc)
    assert parse_front_matter(text).get("doc") == doc.key
    assert headings_of(text) == list(doc.headings)


def test_a_set_made_from_the_templates_passes(tmp_path: Path) -> None:
    write_full_set(tmp_path)
    assert validate_design_set(tmp_path) == []
    assert validate_task_design(tmp_path, TASK) == []


def test_a_missing_doc_fails(tmp_path: Path) -> None:
    write_full_set(tmp_path)
    (tmp_path / by_key("api").path).unlink()
    assert any(by_key("api").path in p for p in validate_design_set(tmp_path))


def test_at_least_one_adr_is_needed(tmp_path: Path) -> None:
    write_full_set(tmp_path)
    for adr in (tmp_path / ADR_DIR).glob("*.md"):
        adr.unlink()
    assert any(ADR_DIR in p for p in validate_design_set(tmp_path))


def test_a_missing_heading_fails(tmp_path: Path) -> None:
    write_full_set(tmp_path)
    path = tmp_path / by_key("data-model").path
    path.write_text(path.read_text(encoding="utf-8").replace("## 状態遷移\n", ""), encoding="utf-8")
    assert any("状態遷移" in p for p in validate_design_set(tmp_path))


def test_headings_out_of_order_fail(tmp_path: Path) -> None:
    write_full_set(tmp_path)
    path = tmp_path / by_key("class-diagram").path
    doc = by_key("class-diagram")
    body = "".join(f"## {h}\n\n未定\n\n" for h in reversed(doc.headings))
    path.write_text(f"---\ndoc: {doc.key}\nstatus: draft\n---\n\n# {doc.title}\n\n{body}", encoding="utf-8")
    assert validate_design_set(tmp_path) != []


def test_the_front_matter_must_name_the_right_kind(tmp_path: Path) -> None:
    write_full_set(tmp_path)
    path = tmp_path / by_key("screens").path
    path.write_text(path.read_text(encoding="utf-8").replace("doc: screens", "doc: api", 1), encoding="utf-8")
    assert any(by_key("screens").path in p for p in validate_design_set(tmp_path))


def test_not_applicable_with_a_reason_passes_without_headings(tmp_path: Path) -> None:
    write_full_set(tmp_path)
    (tmp_path / by_key("screens").path).write_text(
        "---\ndoc: screens\nstatus: not_applicable\nreason: 画面も CLI も無いライブラリのため\n---\n\n# 画面設計書\n",
        encoding="utf-8",
    )
    assert validate_design_set(tmp_path) == []


def test_not_applicable_needs_a_reason(tmp_path: Path) -> None:
    write_full_set(tmp_path)
    (tmp_path / by_key("screens").path).write_text(
        "---\ndoc: screens\nstatus: not_applicable\n---\n\n# 画面設計書\n", encoding="utf-8"
    )
    assert any("reason" in p for p in validate_design_set(tmp_path))


def test_some_kinds_can_never_be_not_applicable(tmp_path: Path) -> None:
    write_full_set(tmp_path)
    (tmp_path / by_key("security").path).write_text(
        "---\ndoc: security\nstatus: not_applicable\nreason: 小さいから\n---\n\n# セキュリティ設計書\n",
        encoding="utf-8",
    )
    assert any(by_key("security").path in p for p in validate_design_set(tmp_path))


def test_an_unknown_status_fails(tmp_path: Path) -> None:
    write_full_set(tmp_path)
    path = tmp_path / by_key("operations").path
    path.write_text(path.read_text(encoding="utf-8").replace("status: draft", "status: done", 1), encoding="utf-8")
    assert any("status" in p for p in validate_design_set(tmp_path))


def test_the_task_design_is_checked_per_task(tmp_path: Path) -> None:
    write_full_set(tmp_path)
    assert any("F001-T002" in p for p in validate_task_design(tmp_path, "F001-T002"))
