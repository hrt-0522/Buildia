"""コミットのメールアドレスを匿名（noreply）に限る（#225、ADR 0063）。

  uv run python tools/check_commit_emails.py origin/main..HEAD   # 範囲のコミットを見る
  uv run python tools/check_commit_emails.py --all               # 履歴のすべてを見る

作者と記録者のどちらも、次の形でなければ落ちる。公開するリポジトリに、本当のメールアドレスを残さないため。

- `<ID>+<名前>@users.noreply.github.com`（GitHub の noreply。人と dependabot）
- `noreply@github.com`（GitHub の画面や API でのマージ）
- `noreply@anthropic.com`（Claude）
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ALLOWED = re.compile(r"^([^@\s]+@users\.noreply\.github\.com|noreply@github\.com|noreply@anthropic\.com)$", re.I)
SEP = "\x1f"


def allowed(address: str) -> bool:
    return bool(ALLOWED.match(address))


def problems(repo: Path, *revs: str) -> list[str]:
    """範囲のコミットのうち、許した形でないメールアドレスを使ったものの説明。"""
    out = subprocess.run(
        ["git", "log", f"--format=%H{SEP}%ae{SEP}%ce", *revs],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    found: list[str] = []
    for line in out.splitlines():
        sha, author, committer = line.split(SEP)
        for role, address in (("作者", author), ("記録者", committer)):
            if not allowed(address):
                found.append(f"{sha[:12]} の{role}のメールアドレス {address} は noreply ではない")
    return found


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    found = problems(Path.cwd(), *argv)
    for problem in found:
        print(problem)
    if found:
        print("git config user.email を 77101897+hrt-0522@users.noreply.github.com にして、コミットを作り直す")
        return 1
    print("コミットのメールアドレスはすべて noreply")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
