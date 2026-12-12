"""前の名前の受け口（launchd の dev.application-creator.jobs が動かす `python -m application_creator.jobs watch`）。

見張りを新しい名前（dev.buildia.jobs）で置き直し、古い名前の登録を外す。外すとこの見張りは止まり、
そのあとは新しい見張りが依頼を動かす。Mac の受け口がみな移ったら、このパッケージは消してよい。
"""

import argparse
import sys
from pathlib import Path

from buildia.jobs import launchd


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m application_creator.jobs")
    sub = parser.add_subparsers(dest="command", required=True)
    watch = sub.add_parser("watch")
    watch.add_argument("--root", type=Path, required=True)
    watch.add_argument("--uv", default="uv")
    args = parser.parse_args(argv)
    launchd.install(args.root.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
