"""型（プロファイル）の新しい版を台帳（src/buildia/profiles/profiles.lock.json）に足す（ADR 0065）。

uv run python tools/lock_profile.py python-service@v2   # 足す。もう台帳にあって中身が違えば断る
uv run python tools/lock_profile.py --check             # 台帳と合わない版があれば 1 で終わる

一度使った版は書き換えない。直したいときは新しい版（v<N+1>）のフォルダを作って足す。
"""

import argparse
import sys
from pathlib import Path

from buildia.core.profiles import PROFILES_DIR, ProfileError, add_to_lock, check_lock


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="tools/lock_profile.py")
    parser.add_argument("ref", nargs="?", help="<名前>@v<版>")
    parser.add_argument("--root", type=Path, default=PROFILES_DIR)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.check or not args.ref:
        problems = check_lock(args.root)
        for p in problems:
            print(p)
        return 1 if problems else 0
    try:
        found = add_to_lock(args.root, args.ref)
    except ProfileError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"{args.ref} {found}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
