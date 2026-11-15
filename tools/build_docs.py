"""docs/*.md（正本）から docs/site/*.html（人が読むサイト）を作る。

  uv run --group docs python tools/build_docs.py          # 作り直す
  uv run --group docs python tools/build_docs.py --check  # 作り直しが要るなら 1 で終わる（CI 用）

md の書き方（ふつうの md に、次の約束を足す）
  - 先頭の front matter：title、kicker、lead、meta（[見出し, 値] の並び。値は md）、numbered（h2 に番号を振るか）
  - h2 の前の行に {#id} を書くと、その h2 から次の h2 までが <section id="id"> になる。サイドバーの目次もここから作る
  - 表や段落の前の行に {.label-first} などを書くと、その class が付く
  - 図：<!-- figure: diagrams/xxx.svg | 図の説明 -->  （SVG は docs/diagrams/ に置き、HTML に埋め込む）
  - 流れ：<!-- flow: 要求定義(人) | 要件定義 | … -->  （(人) を付けた段は点線になる）
  - 別の文書へのリンクは xxx.md と書く。HTML では xxx.html になる
"""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from markdown_it import MarkdownIt
from mdit_py_plugins.attrs import attrs_block_plugin, attrs_plugin
from mdit_py_plugins.front_matter import front_matter_plugin

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SITE = DOCS / "site"
CSS_SRC = DOCS / "assets" / "docs.css"

# サイトに並べるページ（この順でサイドバーに出る）：(md の名前, サイドバーの見出し)
PAGES: list[tuple[str, str]] = [
    ("index", "ホーム"),
    ("requirements", "要件定義書"),
    ("basic-design", "基本設計書"),
]

FIGURE = re.compile(r"<!--\s*figure:\s*(\S+)\s*\|\s*(.*?)\s*-->")
FLOW = re.compile(r"<!--\s*flow:\s*(.*?)\s*-->")
H2 = re.compile(r'<h2 id="([^"]+)">(.*?)</h2>')
DOC_LINK = re.compile(r'href="([a-z0-9-]+)\.md(#[^"]*)?"')
TAG = re.compile(r"<[^>]+>")


def markdown() -> MarkdownIt:
    return (
        MarkdownIt("commonmark", {"html": True})
        .enable("table")
        .use(front_matter_plugin)
        .use(attrs_block_plugin)
        .use(attrs_plugin)
    )


def front_matter(md: MarkdownIt, text: str) -> dict[str, Any]:
    for token in md.parse(text):
        if token.type == "front_matter":
            return yaml.safe_load(token.content) or {}
    raise SystemExit("front matter がない")


def figure(match: re.Match[str]) -> str:
    svg = (DOCS / match.group(1)).read_text(encoding="utf-8").strip()
    caption = html.escape(match.group(2))
    return f'<figure class="diagram">\n{svg}\n<figcaption>{caption}</figcaption>\n</figure>'


def flow(match: re.Match[str]) -> str:
    steps = []
    for raw in match.group(1).split("|"):
        name = raw.strip()
        human = name.endswith("(人)")
        name = name.removesuffix("(人)").strip()
        cls = "step human" if human else "step"
        steps.append(f'<span class="{cls}">{html.escape(name)}</span>')
    return '<div class="flow" aria-hidden="true">' + '<span class="arrow">→</span>'.join(steps) + "</div>"


def sections(body: str, numbered: bool) -> tuple[str, list[tuple[str, str]]]:
    """h2 ごとに <section> で包む。目次（id, 見出し）も返す。"""
    parts = H2.split(body)
    head, rest = parts[0], parts[1:]
    out = [head.strip()] if head.strip() else []
    toc = []
    for i in range(0, len(rest), 3):
        section_id, title, content = rest[i], rest[i + 1], rest[i + 2]
        num = i // 3 + 1
        label = TAG.sub("", title)
        toc.append((section_id, f"{num}. {label}" if numbered else label))
        num_html = f'<span class="num">{num}</span>' if numbered else ""
        out.append(f'<section id="{section_id}">\n<h2>{num_html}{title}</h2>\n{content.strip()}\n</section>')
    return "\n\n".join(out), toc


def sidebar(current: str, toc: list[tuple[str, str]]) -> str:
    lines = [
        '<aside class="sidebar">',
        '  <a class="site-title" href="index.html">baton<span>設計文書</span></a>',
        '  <nav aria-label="文書">',
        '    <ol class="site-nav">',
    ]
    for name, title in PAGES:
        if name == current:
            lines.append(f'      <li class="current"><a href="{name}.html" aria-current="page">{html.escape(title)}</a>')
            if toc:
                lines.append('        <ol class="page-toc">')
                lines += [f'          <li><a href="#{sid}">{html.escape(label)}</a></li>' for sid, label in toc]
                lines.append("        </ol>")
            lines.append("      </li>")
        else:
            lines.append(f'      <li><a href="{name}.html">{html.escape(title)}</a></li>')
    lines += ["    </ol>", "  </nav>", "</aside>"]
    return "\n".join(lines)


def build_page(md: MarkdownIt, name: str) -> str:
    text = (DOCS / f"{name}.md").read_text(encoding="utf-8")
    fm = front_matter(md, text)
    body = md.render(text)
    body = FIGURE.sub(figure, body)
    body = FLOW.sub(flow, body)
    body = DOC_LINK.sub(lambda m: f'href="{m.group(1)}.html{m.group(2) or ""}"', body)
    body, toc = sections(body, bool(fm.get("numbered")))

    meta = ""
    if fm.get("meta"):
        rows = "\n".join(
            f"    <dt>{html.escape(str(k))}</dt><dd>{DOC_LINK.sub(lambda m: f'href=\"{m.group(1)}.html\"', md.renderInline(str(v)))}</dd>"
            for k, v in fm["meta"]
        )
        meta = f'\n  <dl class="meta">\n{rows}\n  </dl>'
    lead = f'\n  <p class="lead">{md.renderInline(fm["lead"])}</p>' if fm.get("lead") else ""

    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(fm["title"])}</title>
<link rel="stylesheet" href="assets/docs.css">
</head>
<body>
<!-- docs/{name}.md から tools/build_docs.py で作った。直接書き換えない -->
<div class="site">
{sidebar(name, toc)}

<main class="content">

<header class="doc-header">
  <div class="kicker">{html.escape(fm["kicker"])}</div>
  <h1>{html.escape(fm["title"])}</h1>{lead}{meta}
</header>

{body}

<footer class="doc-footer">baton · docs/{name}.md</footer>

</main>
</div>
</body>
</html>
"""


def main() -> int:
    check = "--check" in sys.argv
    md = markdown()
    outputs = {SITE / f"{name}.html": build_page(md, name) for name, _ in PAGES}
    outputs[SITE / "assets" / "docs.css"] = CSS_SRC.read_text(encoding="utf-8")

    expected = set(outputs)
    present = {p for p in SITE.rglob("*") if p.is_file()} if SITE.exists() else set()
    stale = sorted(str(p.relative_to(ROOT)) for p, text in outputs.items() if not p.exists() or p.read_text(encoding="utf-8") != text)
    extra = sorted(str(p.relative_to(ROOT)) for p in present - expected)

    if check:
        if stale or extra:
            print("docs/site が md と合っていない：" + ", ".join(stale + extra), file=sys.stderr)
            print("uv run --group docs python tools/build_docs.py で作り直す", file=sys.stderr)
            return 1
        return 0

    for p in present - expected:
        p.unlink()
    for p, text in outputs.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
