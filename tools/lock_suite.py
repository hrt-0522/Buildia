"""問題のセットの新しい版を台帳（evals/suites.lock.json）に足す（docs/evaluation.md の「問題のセット」）。

uv run python tools/lock_suite.py starter@v2     # 足す。もう台帳にあって中身が違えば断る
uv run python tools/lock_suite.py --check        # 台帳と合わない版があれば 1 で終わる

一度使った版は書き換えない。直したいときは新しい版（v<N+1>）のフォルダを作って足す。
"""

import argparse
import sys
from pathlib import Path

from application_creator.evaluation.suites import DEFAULT_EVALS, SuiteError, add_to_lock, check_lock


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="tools/lock_suite.py")
    parser.add_argument("ref", nargs="?", help="<名前>@v<版>")
    parser.add_argument("--evals", type=Path, default=DEFAULT_EVALS)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.check or not args.ref:
        problems = check_lock(args.evals)
        for p in problems:
            print(p)
        return 1 if problems else 0
    try:
        found = add_to_lock(args.evals, args.ref)
    except SuiteError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"{args.ref} {found}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
