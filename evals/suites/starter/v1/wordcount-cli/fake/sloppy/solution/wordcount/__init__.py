"""行・単語・文字を数える。"""

import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    data = Path(argv[0]).read_bytes()
    text = data.decode("utf-8")
    print(f"{text.count(chr(10))} {len(text.split())} {len(data)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
