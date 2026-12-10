"""行・単語・文字を数える。"""

import sys
from pathlib import Path


def count(text: str) -> tuple[int, int, int]:
    return text.count("\n"), len(text.split()), len(text)


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("使い方：python -m wordcount <ファイル>", file=sys.stderr)
        return 2
    try:
        text = Path(argv[0]).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"読めない：{exc}", file=sys.stderr)
        return 2
    lines, words, chars = count(text)
    print(f"{lines} {words} {chars}")
    return 0
