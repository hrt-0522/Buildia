"""プロダクトの設計物（md・JSON）から、人が読む HTML を作る（要件定義書 4 節、基本設計書 4.2 節）。"""

import json
from pathlib import Path

from application_creator.adapters.docsite import SITE, render_changed

TASKS = {
    "feature_id": "F001",
    "tasks": [
        {"id": "T1", "title": "読み込み", "acceptance": ["空のファイルは空の一覧"]},
        {"id": "T2", "title": "集計", "acceptance": ["合計を返す", "<b>太字</b>にしない"], "deps": ["T1"]},
    ],
}


def product(tmp_path: Path) -> Path:
    f = tmp_path / "docs/baton/F001"
    f.mkdir(parents=True)
    (f / "tasks.json").write_text(json.dumps(TASKS, ensure_ascii=False), encoding="utf-8")
    (f / "requirements.md").write_text("# 要件定義書\n\n## 目的\n\n合計を出す。\n", encoding="utf-8")
    (f / "basic-design.md").write_text(
        "# 基本設計書\n\n```mermaid\nerDiagram\n  ROW ||--o{ CELL : has\n```\n\n<script>alert(1)</script>\n",
        encoding="utf-8",
    )
    (f / "request.md").write_text("合計がほしい。\n", encoding="utf-8")
    t = tmp_path / "docs/baton/tasks/F001-T2"
    t.mkdir(parents=True)
    (t / "design.md").write_text("# 詳細設計書\n\n## 目的\n\n集計する。\n", encoding="utf-8")
    return tmp_path


def page(root: Path, rel: str) -> str:
    return (root / SITE / rel).read_text(encoding="utf-8")


def test_a_changed_design_document_gets_its_page(tmp_path: Path) -> None:
    root = product(tmp_path)
    written = render_changed(root, ["docs/baton/F001/requirements.md"])
    assert written == [f"{SITE}/F001/requirements.html"]
    html = page(root, "F001/requirements.html")
    assert "<h2" in html
    assert "合計を出す。" in html
    # どのページにも、その機能のページとタスクのページへの目次がある
    for link in ("request.html", "basic-design.html", "tasks.html", "../tasks/F001-T1.html", "../tasks/F001-T2.html"):
        assert f'href="{link}"' in html


def test_the_task_list_becomes_a_table_with_links_to_task_designs(tmp_path: Path) -> None:
    root = product(tmp_path)
    render_changed(root, ["docs/baton/F001/tasks.json"])
    html = page(root, "F001/tasks.html")
    assert "合計を返す" in html
    assert "&lt;b&gt;太字&lt;/b&gt;" in html  # JSON の中身はエスケープする
    assert 'href="../tasks/F001-T2.html"' in html
    assert "T1" in html.split("集計")[1]  # 依存先が載っている


def test_diagrams_are_drawn_and_raw_html_is_not_passed_through(tmp_path: Path) -> None:
    root = product(tmp_path)
    render_changed(root, ["docs/baton/F001/basic-design.md"])
    html = page(root, "F001/basic-design.html")
    assert '<pre class="mermaid">' in html
    assert "mermaid" in html.split("<script")[1]
    assert "<script>alert(1)</script>" not in html


def test_a_task_design_page_links_back_to_its_feature(tmp_path: Path) -> None:
    root = product(tmp_path)
    assert render_changed(root, ["docs/baton/tasks/F001-T2/design.md"]) == [f"{SITE}/tasks/F001-T2.html"]
    html = page(root, "tasks/F001-T2.html")
    assert "集計する。" in html
    assert 'href="../F001/requirements.html"' in html


def test_other_changes_make_no_pages(tmp_path: Path) -> None:
    root = product(tmp_path)
    assert render_changed(root, ["src/app.py", "docs/baton/project.json", f"{SITE}/F001/tasks.html"]) == []
    assert not (root / SITE).exists()


def test_pages_are_the_same_every_time(tmp_path: Path) -> None:
    root = product(tmp_path)
    render_changed(root, ["docs/baton/F001/requirements.md"])
    first = page(root, "F001/requirements.html")
    render_changed(root, ["docs/baton/F001/requirements.md"])
    assert page(root, "F001/requirements.html") == first


def test_a_removed_document_removes_its_page(tmp_path: Path) -> None:
    root = product(tmp_path)
    render_changed(root, ["docs/baton/F001/requirements.md"])
    (root / "docs/baton/F001/requirements.md").unlink()
    render_changed(root, ["docs/baton/F001/requirements.md"])
    assert not (root / SITE / "F001/requirements.html").exists()
