"""文書の鮮度（#112）：コードを変えた PR は、対応する文書も同じ PR で直す。

  uv run python tools/check_docs_freshness.py            # origin/main からの差分を見る
  uv run python tools/check_docs_freshness.py BASE_REF   # 比べる先を変える

PR の本文は、GitHub Actions の GITHUB_EVENT_PATH から読む。直す必要がないときは、
本文に `文書の変更なし：<理由>` を 1 行書く（理由が空なら通らない）。

| 変えたもの | 一緒に直す文書（どれか 1 つ） |
|---|---|
| 構成（src の .py を足す・消す・名前を変える、pyproject.toml） | docs/basic-design.md |
| 振る舞い（src の中身、役の指示・スキル、画面） | docs/*.md |
| 開発の決まり（.github/、tools/） | CLAUDE.md か docs/documents.md |

tests/ と、作り直したもの（docs/site/・schemas/・uv.lock）だけの変更は対象にしない。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

REASON = re.compile(r"^文書の変更なし：\s*(\S.*)$", re.M)
SRC = "src/application_creator/"
GENERATED_UI = SRC + "server/static/"


def _paths(change: tuple[str, str]) -> list[str]:
    """名前を変えたもの（R…）は、前と後の両方の名前。"""
    return change[1].split("\t")


def _is_doc(path: str) -> bool:
    return path.startswith("docs/") and path.endswith(".md")


def _needs(changes: list[tuple[str, str]]) -> list[tuple[str, set[str]]]:
    """(何を変えたか, 直してよい文書の候補) の一覧。候補が空集合なら docs/*.md のどれでもよい。"""
    needs: list[tuple[str, set[str]]] = []
    for change in changes:
        status = change[0][0]
        for path in _paths(change):
            structural = (path.startswith(SRC) and path.endswith(".py") and status in "ADR") or path == "pyproject.toml"
            if structural:
                needs.append((f"構成（{path}）", {"docs/basic-design.md"}))
            elif path.startswith(SRC) or path.startswith("ui/src/"):
                needs.append((f"振る舞い（{path}）", set()))
            elif path.startswith((".github/", "tools/")):
                needs.append((f"開発の決まり（{path}）", {"CLAUDE.md", "docs/documents.md"}))
    return needs


def problems(changes: list[tuple[str, str]], body: str) -> list[str]:
    """変えたファイル（git diff --name-status の行を (状態, パス) にしたもの）と PR の本文から、足りない文書。"""
    if REASON.search(body):
        return []
    touched = {p for c in changes for p in _paths(c)}
    docs = {p for p in touched if _is_doc(p) and not p.startswith("docs/site/")}
    out = []
    for what, allowed in _needs(changes):
        if allowed and not (touched & allowed):
            out.append(f"{what}：{' か '.join(sorted(allowed))} も直す")
        elif not allowed and not docs:
            out.append(f"{what}：docs/*.md のどれかも直す")
    return list(dict.fromkeys(out))


def _changes(base: str) -> list[tuple[str, str]]:
    out = subprocess.run(
        ["git", "diff", "--name-status", f"{base}...HEAD"], capture_output=True, text=True, check=True
    ).stdout
    pairs = (line.split("\t", 1) for line in out.splitlines() if "\t" in line)
    return [(status, rest) for status, rest in pairs]


def _body() -> str:
    event = os.environ.get("GITHUB_EVENT_PATH")
    if not event or not Path(event).exists():
        return ""
    data = json.loads(Path(event).read_text(encoding="utf-8"))
    return str((data.get("pull_request") or {}).get("body") or "")


def main(argv: list[str]) -> int:
    base = argv[0] if argv else "origin/main"
    found = problems(_changes(base), _body())
    for line in found:
        print(line)
    if found:
        print("直す必要がないときは、PR の本文に「文書の変更なし：<理由>」を 1 行書く")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
