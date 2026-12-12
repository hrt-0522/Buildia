"""tools/build_docs.py：md から人が読むサイトを作る仕組みのテスト。"""

import re
import shutil
from pathlib import Path

import build_docs
import pytest

REAL_DOCS = Path(__file__).resolve().parent.parent / "docs"


def test_flow_marks_human_steps() -> None:
    match = build_docs.FLOW.search("<!-- flow: 要求定義(人) | 要件定義 -->")
    assert match is not None
    html = build_docs.flow(match)
    assert '<span class="step human">要求定義</span>' in html
    assert '<span class="step">要件定義</span>' in html
    assert html.count('class="arrow"') == 1


def test_sections_wrap_each_h2_and_number_them() -> None:
    body = '<p>前</p>\n<h2 id="a">一</h2>\n<p>x</p>\n<h2 id="b">二</h2>\n<p>y</p>'
    out, toc = build_docs.sections(body, numbered=True)
    assert toc == [("a", "1. 一"), ("b", "2. 二")]
    assert '<section id="a">\n<h2><span class="num">1</span>一</h2>\n<p>x</p>\n</section>' in out
    assert out.startswith("<p>前</p>")


def test_sections_without_numbers() -> None:
    _, toc = build_docs.sections('<h2 id="a">一</h2>', numbered=False)
    assert toc == [("a", "一")]


@pytest.fixture
def docs(tmp_path: Path) -> Path:
    """本物の docs をまるごと写した作業用のフォルダ。"""
    copy = tmp_path / "docs"
    shutil.copytree(REAL_DOCS, copy)
    return copy


def test_real_docs_are_in_sync() -> None:
    """コミットされた docs/site が md から作ったものと一致する（CI でも --check で見る）。"""
    assert build_docs.main(["--check"], REAL_DOCS) == 0


def test_every_page_has_attrs_figures_and_links_resolved(docs: Path) -> None:
    for path, text in build_docs.build(docs).items():
        if path.suffix != ".html":
            continue
        for leftover in ("{#", "{.", "<!-- figure:", "<!-- flow:"):
            assert leftover not in text, f"{path.name}：{leftover} がそのまま残っている"
        assert not re.search(r'href="[a-z0-9-]+\.md', text), f"{path.name}：.md へのリンクが残っている"


def test_check_fails_when_md_changes_without_rebuild(docs: Path) -> None:
    assert build_docs.main([], docs) == 0
    assert build_docs.main(["--check"], docs) == 0
    with (docs / "index.md").open("a", encoding="utf-8") as f:
        f.write("\n追加した段落。\n")
    assert build_docs.main(["--check"], docs) == 1
    assert build_docs.main([], docs) == 0
    assert build_docs.main(["--check"], docs) == 0


def test_rebuild_removes_files_not_generated(docs: Path) -> None:
    stray = docs / "site" / "old.html"
    stray.write_text("古いページ", encoding="utf-8")
    assert build_docs.main(["--check"], docs) == 1
    assert build_docs.main([], docs) == 0
    assert not stray.exists()


def test_adr_pages_live_under_site_adr_with_relative_links(docs: Path) -> None:
    """docs/adr/ の ADR（#179）は site/adr/ に出し、CSS・サイドバー・別の文書へのリンクを 1 つ上から辿る。"""
    (docs / "adr" / "0099-sample.md").write_text(
        "---\ntitle: ADR 0099：試し\nkicker: ADR\nstatus: accepted\ndate: 2026-12-12\n---\n\n"
        "[基本設計書](../basic-design.md#decisions)・[一覧](README.md)・[前](0001-x.md)\n",
        encoding="utf-8",
    )
    outputs = build_docs.build(docs)
    site = docs / "site"
    assert site / "adr" / "index.html" in outputs, "README.md は adr/index.html になる"
    page = outputs[site / "adr" / "0099-sample.html"]
    assert 'href="../assets/docs.css"' in page
    assert 'href="../basic-design.html#decisions"' in page
    assert 'href="index.html"' in page
    assert 'href="0001-x.html"' in page
    assert 'href="../index.html"' in page, "サイドバーのリンクも 1 つ上から"
    assert 'aria-current="page"' in page, "ADR のページでは、サイドバーの ADR の一覧が今のページになる"
    top = outputs[site / "documents.html"]
    assert 'href="adr/index.html"' in top
