"""プロダクトの設計物（md・JSON が正本）から、人が読む HTML を作る（要件定義書 4 節、基本設計書 4.2 節）。

- 置き場所：docs/baton/site/<機能>/{request,requirements,basic-design,tasks}.html と docs/baton/site/tasks/<タスク>.html
- 作るのは、変わった正本のページだけ。ほかのタスクと同じファイルを書かないので、並べて動かしても
  main の取り込みで HTML がコンフリクトしない（全体の目次のページを持たないのも、そのため）
- 目次は、そのページの機能のタスク一覧（tasks.json）から作る
- md の中の生の HTML は通さない（役が書いたものを、そのまま人のブラウザで動かさない）
- 図は Mermaid のコードブロックで書き、ブラウザで描く
"""

import html
import json
import re
from collections.abc import Sequence
from pathlib import Path

from markdown_it import MarkdownIt
from markdown_it.renderer import RendererHTML
from markdown_it.token import Token
from markdown_it.utils import EnvType, OptionsDict

BATON_DOCS = "docs/baton"
SITE = f"{BATON_DOCS}/site"
MERMAID = "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs"

FEATURE_PAGES = [("request", "要求書"), ("requirements", "要件定義書"), ("basic-design", "基本設計書")]
FEATURE_DOC = re.compile(
    rf"^{BATON_DOCS}/([A-Za-z0-9][A-Za-z0-9-]*)/(request\.md|requirements\.md|basic-design\.md|tasks\.json)$"
)
TASK_DOC = re.compile(rf"^{BATON_DOCS}/tasks/([A-Za-z0-9][A-Za-z0-9-]*)/design\.md$")

CSS = """
body{margin:0;font:15px/1.75 system-ui,-apple-system,"Hiragino Sans",sans-serif;color:#1f2328;display:flex}
nav{width:15rem;flex:none;padding:1.5rem 1rem;border-right:1px solid #d0d7de;background:#f6f8fa;min-height:100vh}
nav h2{font-size:.8rem;color:#59636e;margin:1.2rem 0 .3rem}
nav a{display:block;color:#0969da;text-decoration:none;padding:.1rem 0}
nav a.here{font-weight:700;color:#1f2328}
main{max-width:52rem;padding:1.5rem 2.5rem 4rem}
h1{font-size:1.6rem;border-bottom:1px solid #d0d7de;padding-bottom:.4rem}
h2{font-size:1.25rem;margin-top:2rem}
table{border-collapse:collapse;width:100%}
th,td{border:1px solid #d0d7de;padding:.35rem .6rem;vertical-align:top;text-align:left}
th{background:#f6f8fa}
td ul{margin:0;padding-left:1.2rem}
code,pre{font-family:ui-monospace,Menlo,monospace;font-size:.88em;background:#f6f8fa}
pre{padding:.8rem;overflow:auto}
.kicker{color:#59636e;font-size:.85rem}
""".strip()


def _markdown() -> MarkdownIt:
    md = MarkdownIt("commonmark", {"html": False}).enable("table")
    renderer = md.renderer
    assert isinstance(renderer, RendererHTML)
    fence = renderer.rules["fence"]

    def mermaid(self: RendererHTML, tokens: Sequence[Token], idx: int, options: OptionsDict, env: EnvType) -> str:
        token = tokens[idx]
        if token.info.strip() == "mermaid":
            return f'<pre class="mermaid">{html.escape(token.content)}</pre>\n'
        return str(fence(tokens, idx, options, env))

    md.add_render_rule("fence", mermaid)
    return md


def _task_list(root: Path, feature: str) -> list[dict[str, object]]:
    path = root / BATON_DOCS / feature / "tasks.json"
    try:
        tasks = json.loads(path.read_text(encoding="utf-8")).get("tasks", [])
    except (OSError, ValueError, AttributeError):
        return []
    return [t for t in tasks if isinstance(t, dict)]


def _feature_of(root: Path, task_id: str) -> str | None:
    """タスク <機能>-<タスク> の機能。docs/baton/<機能>/ があるものだけ。"""
    head, _, rest = task_id.partition("-")
    return head if rest and (root / BATON_DOCS / head).is_dir() else None


def _nav(root: Path, feature: str, here: str) -> str:
    """目次。どのページも site/ の 1 つ下のフォルダにあるので、ほかのフォルダへは ../ から。"""
    links = [f"<h2>{html.escape(feature)}</h2>"]
    for name, label in [*FEATURE_PAGES, ("tasks", "タスク一覧")]:
        href = f"{name}.html" if here.startswith(f"{feature}/") else f"../{feature}/{name}.html"
        cls = ' class="here"' if here == f"{feature}/{name}" else ""
        links.append(f'<a href="{href}"{cls}>{label}</a>')
    links.append("<h2>タスクの詳細設計</h2>")
    for t in _task_list(root, feature):
        tid = f"{feature}-{t.get('id')}"
        cls = ' class="here"' if here == f"tasks/{tid}" else ""
        links.append(
            f'<a href="../tasks/{tid}.html"{cls}>{html.escape(tid)} {html.escape(str(t.get("title", "")))}</a>'
        )
    return "<nav>\n" + "\n".join(links) + "\n</nav>"


def _page(title: str, kicker: str, nav: str, body: str) -> str:
    mermaid = ""
    if 'class="mermaid"' in body:
        init = "mermaid.initialize({startOnLoad:true});"
        mermaid = f'<script type="module">import mermaid from "{MERMAID}";{init}</script>\n'
    return (
        '<!DOCTYPE html>\n<html lang="ja">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(title)}</title>\n<style>{CSS}</style>\n{mermaid}</head>\n<body>\n{nav}\n"
        f'<main>\n<p class="kicker">{html.escape(kicker)}・Application Creator が md・JSON から作った'
        "ページ（手で直さない）</p>\n"
        f"{body}</main>\n</body>\n</html>\n"
    )


def _tasks_table(feature: str, tasks: list[dict[str, object]]) -> str:
    rows = []
    for t in tasks:
        tid = f"{feature}-{t.get('id')}"
        acceptance = t.get("acceptance") or []
        accept = "".join(f"<li>{html.escape(str(a))}</li>" for a in acceptance) if isinstance(acceptance, list) else ""
        deps = t.get("deps") or []
        dep_text = ", ".join(html.escape(str(d)) for d in deps) if isinstance(deps, list) else ""
        kind = "結合" if t.get("kind") == "integration" else ""
        rows.append(
            f'<tr><td><a href="../tasks/{tid}.html">{html.escape(str(t.get("id")))}</a></td>'
            f"<td>{html.escape(str(t.get('title', '')))} {kind}</td><td>{dep_text}</td>"
            f"<td><ul>{accept}</ul></td><td>{'あり' if t.get('aws') else ''}</td></tr>"
        )
    head = "<tr><th>ID</th><th>名前</th><th>依存先</th><th>受け入れ条件</th><th>AWS</th></tr>"
    return f"<h1>タスク一覧</h1>\n<table>\n{head}\n" + "\n".join(rows) + "\n</table>\n"


def _render(root: Path, rel: str) -> tuple[str, str | None] | None:
    """正本 rel のページ（site からの相対パス、中身）。正本が消えていれば中身は None。関係ないものは None。"""
    md = _markdown()
    if found := FEATURE_DOC.match(rel):
        feature, name = found.group(1), found.group(2)
        stem = name.rsplit(".", 1)[0]
        out = f"{feature}/{stem}.html"
        source = root / rel
        if not source.exists():
            return out, None
        nav = _nav(root, feature, f"{feature}/{stem}")
        if stem == "tasks":
            body = _tasks_table(feature, _task_list(root, feature))
            return out, _page(f"{feature} タスク一覧", feature, nav, body)
        label = dict(FEATURE_PAGES)[stem]
        return out, _page(f"{feature} {label}", f"{feature}・{label}", nav, md.render(source.read_text("utf-8")))
    if found := TASK_DOC.match(rel):
        task_id = found.group(1)
        out = f"tasks/{task_id}.html"
        source = root / rel
        if not source.exists():
            return out, None
        feature = _feature_of(root, task_id)
        nav = _nav(root, feature, f"tasks/{task_id}") if feature else "<nav></nav>"
        return out, _page(f"{task_id} 詳細設計書", f"{task_id}・詳細設計書", nav, md.render(source.read_text("utf-8")))
    return None


def render_changed(root: Path, changed: list[str]) -> list[str]:
    """変わった正本のページを作り直す（正本が消えていればページも消す）。書いた・消したページの一覧を返す。"""
    touched = []
    for rel in sorted(set(changed)):
        rendered = _render(root, rel)
        if rendered is None:
            continue
        out, text = rendered
        target = root / SITE / out
        if text is None:
            if target.exists():
                target.unlink()
                touched.append(f"{SITE}/{out}")
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        touched.append(f"{SITE}/{out}")
    return touched
