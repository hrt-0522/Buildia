"""API の壊す変更を、例外の表と照らして確かめる（docs/api.md#rules）。

  docker run ... tufin/oasdiff breaking base.json head.json --format json > changes.json
  uv run python tools/check_api_breaking.py changes.json [--pr N]

oasdiff の出した壊す変更（level 3）のうち、api/breaking-changes.json に「この PR（--pr）で壊すと決めた」
行が無いものが 1 つでもあれば 1 で終わる。--pr が無い（手元）ときは、表は効かない。
表の読み方と約束は src/application_creator/core/api_changes.py にある。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from application_creator.core.api_changes import AcceptedBreaks, unaccepted

ROOT = Path(__file__).resolve().parent.parent
TABLE = ROOT / "api" / "breaking-changes.json"


def main(argv: list[str], table_path: Path = TABLE) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("changes", type=Path, help="oasdiff breaking --format json の出力")
    parser.add_argument("--pr", type=int, default=None, help="今の PR の番号（その PR の行だけが効く）")
    args = parser.parse_args(argv)
    table = AcceptedBreaks.model_validate_json(table_path.read_text(encoding="utf-8"))
    text = args.changes.read_text(encoding="utf-8").strip()
    changes = json.loads(text) if text else []
    left = unaccepted(changes, table, args.pr)
    accepted = [c for c in changes if c.get("level") == 3 and c not in left]
    for c in accepted:
        print(f"認めた（表の行、PR #{args.pr}）：{c.get('id')} {c.get('operation')} {c.get('path')}")
    for c in left:
        print(f"壊す変更：{c.get('id')} {c.get('operation')} {c.get('path')} — {c.get('text')}")
    if left:
        print(
            f"壊す変更が {len(left)} 件ある。v1 の中では足すだけにする（docs/api.md#rules）。"
            "どうしても壊すなら、api/breaking-changes.json に理由と PR 番号つきの行を足す"
        )
        return 1
    print(f"壊す変更なし（認めたもの {len(accepted)} 件）")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
