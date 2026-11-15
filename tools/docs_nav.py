"""docs/ の HTML のサイドバー（サイトのナビと、そのページの目次）を作り直す。

ページの一覧は PAGES に書く。各ページの目次は、そのページの <section id="..."> の <h2> から作る。
サイドバーは <!-- nav:start --> と <!-- nav:end --> の間に入る。手で書き換えない。

  uv run python tools/docs_nav.py          # 書き換える
  uv run python tools/docs_nav.py --check  # 書き換えが要るなら 1 で終わる（CI 用）
"""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"

# サイトに並べるページ（この順でサイドバーに出る）
PAGES: list[tuple[str, str]] = [
    ("index.html", "ホーム"),
    ("requirements.html", "要件定義書"),
    ("basic-design.html", "基本設計書"),
    ("spikes.html", "スパイクの結果"),
    ("plan.html", "実装計画"),
]

START = "<!-- nav:start -->"
END = "<!-- nav:end -->"
SECTION = re.compile(r'<section id="([^"]+)">\s*<h2>(.*?)</h2>', re.S)
NUM = re.compile(r'<span class="num">(.*?)</span>')
TAG = re.compile(r"<[^>]+>")


def page_toc(text: str) -> list[tuple[str, str]]:
    items = []
    for section_id, heading in SECTION.findall(text):
        num = NUM.search(heading)
        label = TAG.sub("", NUM.sub("", heading)).strip()
        if num:
            label = f"{num.group(1)}. {label}"
        items.append((section_id, html.unescape(label)))
    return items


def render(current: str, toc: list[tuple[str, str]]) -> str:
    lines = [
        START,
        '<aside class="sidebar">',
        '  <a class="site-title" href="index.html">baton<span>設計文書</span></a>',
        '  <nav aria-label="文書">',
        '    <ol class="site-nav">',
    ]
    for file, title in PAGES:
        if file == current:
            lines.append(f'      <li class="current"><a href="{file}" aria-current="page">{html.escape(title)}</a>')
            if toc:
                lines.append('        <ol class="page-toc">')
                for section_id, label in toc:
                    lines.append(f'          <li><a href="#{section_id}">{html.escape(label)}</a></li>')
                lines.append("        </ol>")
            lines.append("      </li>")
        else:
            lines.append(f'      <li><a href="{file}">{html.escape(title)}</a></li>')
    lines += ["    </ol>", "  </nav>", "</aside>", END]
    return "\n".join(lines)


def main() -> int:
    check = "--check" in sys.argv
    stale = []
    for file, _ in PAGES:
        path = DOCS / file
        text = path.read_text(encoding="utf-8")
        if START not in text or END not in text:
            print(f"{file}: {START} と {END} がない", file=sys.stderr)
            return 2
        before, rest = text.split(START, 1)
        _, after = rest.split(END, 1)
        new = before + render(file, page_toc(text)) + after
        if new != text:
            stale.append(file)
            if not check:
                path.write_text(new, encoding="utf-8")
    if check and stale:
        print("サイドバーが古い: " + ", ".join(stale), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
