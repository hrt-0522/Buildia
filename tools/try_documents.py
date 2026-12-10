"""M16：手持ちのリポジトリが、32 本の文書の表の検査（新しいプロダクトと同じ型）を、読むだけで通るかを確かめる。
受け口から動かす（Textbook Creator の clone の場所を渡す）：

  {"kind": "try", "script": "try_documents.py", "args": ["~/Private/Tech/Dev/textbook-creator"]}

表は docs/documents.md か docs/README.md から探す（core/design_docs.py の documents_table）。
リポジトリには何も書かない。結果は runs/M16-documents/checks.json（--out で変えられる）。問題があれば 1 で終わる。
"""

import json
import sys
from pathlib import Path

from application_creator.core.design_docs import documents_table, validate_documents

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M16-documents" / "checks.json"


def main(argv: list[str]) -> int:
    if not argv:
        print("使い方：try_documents.py <リポジトリの場所> [--out <結果の JSON>]", file=sys.stderr)
        return 2
    repo = Path(argv[0]).expanduser().resolve()
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else OUT
    table = documents_table(repo)
    problems = validate_documents(repo)
    result = {
        "repo": str(repo),
        "table": table.relative_to(repo).as_posix() if table else None,
        "problems": problems,
        "ok": not problems,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
