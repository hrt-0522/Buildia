"""docs/*.md（正本）から docs/site/*.html（人が読むサイト）を作る。

  uv run python tools/build_docs.py          # 作り直す
  uv run python tools/build_docs.py --check  # 作り直しが要るなら 1 で終わる（CI 用）

md の書き方（ふつうの md に、次の約束を足す）
  - 先頭の front matter：title、kicker、lead、meta（[見出し, 値] の並び。値は md）、numbered（h2 に番号を振るか）
  - h2 の前の行に {#id} を書くと、その h2 から次の h2 までが <section id="id"> になる。サイドバーの目次もここから作る
  - 表や段落の前の行に {.label-first} などを書くと、その class が付く
  - 図：<!-- figure: diagrams/xxx.svg | 図の説明 -->  （SVG は docs/diagrams/ に置き、HTML に埋め込む）
  - 流れ：<!-- flow: 要求定義(人) | 要件定義 | … -->  （(人) を付けた段は点線になる）
  - 別の文書へのリンクは xxx.md と書く。HTML では xxx.html になる（README.md は index.html）
  - 設計判断の記録（ADR）は docs/adr/NNNN-<名前>.md。一覧は docs/adr/README.md。site/adr/ に出す。
    サイドバーには一覧だけを出し、ADR のページでは一覧を今のページにする。front matter に status・date も書く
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

# サイトに並べるページ（この順でサイドバーに出る）：(md の名前, サイドバーの見出し)
PAGES: list[tuple[str, str]] = [
    ("index", "ホーム"),
    ("roadmap-2026-12-17", "ロードマップ"),
    ("requirements", "要件定義書"),
    ("basic-design", "基本設計書"),
    ("documents", "文書の一覧"),
    ("stakeholders", "利用者と関係者"),
    ("constraints", "制約"),
    ("crosscutting", "横断の考え方"),
    ("charter", "憲章"),
    ("security", "セキュリティ"),
    ("api", "API の設計"),
    ("screens", "画面設計書"),
    ("observability", "観測の設計"),
    ("evaluation", "評価の設計"),
    ("quality", "品質の要件"),
    ("testing", "テストの方針"),
    ("slo", "監視の目標"),
    ("operations", "運用の手順"),
    ("postmortems", "障害の振り返り"),
    ("manual", "使い方"),
    ("dependencies", "依存とライセンス"),
    ("glossary", "用語集"),
    ("adr/README", "設計判断の記録（ADR）"),
]

# サイドバーに出さず、ある親のページの下に並べるページ：(フォルダ, 親のページ)
FOLDERS: list[tuple[str, str]] = [("adr", "adr/README")]

FIGURE = re.compile(r"<!--\s*figure:\s*(\S+)\s*\|\s*(.*?)\s*-->")
FLOW = re.compile(r"<!--\s*flow:\s*(.*?)\s*-->")
H2 = re.compile(r'<h2 id="([^"]+)">(.*?)</h2>')
DOC_LINK = re.compile(r'href="((?:\.\./|[a-z0-9-]+/)*)([A-Za-z0-9-]+)\.md(#[^"]*)?"')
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


def html_name(name: str) -> str:
    """md の名前（docs からの相対、拡張子なし）から、site の下の HTML の名前。README は index にする。"""
    head, _, last = name.rpartition("/")
    last = "index" if last == "README" else last
    return f"{head}/{last}" if head else last


def up(name: str) -> str:
    """そのページから site の一番上へ戻る相対パス。"""
    return "../" * name.count("/")


def doc_links(text: str) -> str:
    """別の文書への xxx.md のリンクを xxx.html にする（README.md は index.html）。"""
    return DOC_LINK.sub(lambda m: f'href="{m.group(1)}{html_name(m.group(2))}.html{m.group(3) or ""}"', text)


def figure(docs: Path, match: re.Match[str]) -> str:
    svg = (docs / match.group(1)).read_text(encoding="utf-8").strip()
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


def sidebar(current: str, toc: list[tuple[str, str]], base: str = "") -> str:
    """current はサイドバーで今のページとして示すもの。base は site の一番上へ戻る相対パス。"""
    lines = [
        '<aside class="sidebar">',
        f'  <a class="site-title" href="{base}index.html">Buildia<span>設計文書</span></a>',
        '  <nav aria-label="文書">',
        '    <ol class="site-nav">',
    ]
    for name, title in PAGES:
        if name == current:
            link = f'<a href="{base}{html_name(name)}.html" aria-current="page">{html.escape(title)}</a>'
            lines.append(f'      <li class="current">{link}')
            if toc:
                lines.append('        <ol class="page-toc">')
                lines += [f'          <li><a href="#{sid}">{html.escape(label)}</a></li>' for sid, label in toc]
                lines.append("        </ol>")
            lines.append("      </li>")
        else:
            lines.append(f'      <li><a href="{base}{html_name(name)}.html">{html.escape(title)}</a></li>')
    lines += ["    </ol>", "  </nav>", "</aside>"]
    return "\n".join(lines)


def build_page(md: MarkdownIt, docs: Path, name: str, nav: str | None = None) -> str:
    """nav は、サイドバーで今のページとして示すもの（既定は name 自身）。"""
    text = (docs / f"{name}.md").read_text(encoding="utf-8")
    fm = front_matter(md, text)
    body = md.render(text)
    body = FIGURE.sub(lambda m: figure(docs, m), body)
    body = FLOW.sub(flow, body)
    body = doc_links(body)
    body, toc = sections(body, bool(fm.get("numbered")))

    meta = ""
    if fm.get("meta"):
        rows = "\n".join(
            f"    <dt>{html.escape(str(k))}</dt><dd>{doc_links(md.renderInline(str(v)))}</dd>" for k, v in fm["meta"]
        )
        meta = f'\n  <dl class="meta">\n{rows}\n  </dl>'
    lead = f'\n  <p class="lead">{md.renderInline(fm["lead"])}</p>' if fm.get("lead") else ""

    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(fm["title"])}</title>
<link rel="stylesheet" href="{up(name)}assets/docs.css">
</head>
<body>
<!-- docs/{name}.md から tools/build_docs.py で作った。直接書き換えない -->
<div class="site">
{sidebar(nav or name, toc, up(name))}

<main class="content">

<header class="doc-header">
  <div class="kicker">{html.escape(fm["kicker"])}</div>
  <h1>{html.escape(fm["title"])}</h1>{lead}{meta}
</header>

{body}

<footer class="doc-footer">Buildia · docs/{name}.md</footer>

</main>
</div>
</body>
</html>
"""


def build(docs: Path) -> dict[Path, str]:
    """作るべきファイル（docs/site の下の絶対パス）と中身。"""
    md = markdown()
    site = docs / "site"
    outputs = {site / f"{html_name(name)}.html": build_page(md, docs, name) for name, _ in PAGES}
    for folder, parent in FOLDERS:
        for path in sorted((docs / folder).glob("*.md")):
            name = f"{folder}/{path.stem}"
            if path.stem != "README":
                outputs[site / f"{html_name(name)}.html"] = build_page(md, docs, name, nav=parent)
    outputs[site / "assets" / "docs.css"] = (docs / "assets" / "docs.css").read_text(encoding="utf-8")
    return outputs


def drift(docs: Path, outputs: dict[Path, str]) -> list[Path]:
    """docs/site のうち、作り直しで変わる・増える・消えるファイル。"""
    site = docs / "site"
    present = {p for p in site.rglob("*") if p.is_file()} if site.exists() else set()
    changed = [p for p, text in outputs.items() if not p.exists() or p.read_text(encoding="utf-8") != text]
    return sorted(changed + list(present - set(outputs)))


def write(docs: Path, outputs: dict[Path, str]) -> None:
    for p in drift(docs, outputs):
        if p not in outputs:
            p.unlink()
    for p, text in outputs.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


def main(argv: list[str], docs: Path = ROOT / "docs") -> int:
    outputs = build(docs)
    if "--check" in argv:
        stale = drift(docs, outputs)
        if stale:
            names = ", ".join(str(p.relative_to(docs.parent)) for p in stale)
            print(f"docs/site が md と合っていない：{names}", file=sys.stderr)
            print("uv run python tools/build_docs.py で作り直す", file=sys.stderr)
            return 1
        return 0
    write(docs, outputs)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
