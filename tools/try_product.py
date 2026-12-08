"""本物のプロダクトを作る：要求書 1 つから、GitHub のリポジトリの作成・計画・タスク・main へのマージまで。
試し（try_feature.py）と違い、作ったものは消さない。同じ名前のものがあれば、作らずに止まる。受け口から動かす：

  {"kind": "try", "script": "try_product.py",
   "args": ["--request", "runs/requests/<名前>.md", "--title", "<題>", "--name", "<リポジトリの名前>"]}

置き場所は runs/products/<名前>/（<名前>/ がプロダクトの写し、home/ がランナーの状態）。
終わったら summary.json に、リポジトリの URL・タスク・PR・かかった時間と額を書く。
"""

import argparse
import json
import re
import sys
import time
import traceback
from pathlib import Path

from application_creator.adapters.github import GitHub, GitHubError
from application_creator.adapters.keychain import GITHUB_PAT_SERVICE, read_secret
from application_creator.adapters.state import StateStore
from application_creator.runner.__main__ import main as runner_main

ROOT = Path(__file__).resolve().parent.parent
OUT_ROOT = ROOT / "runs" / "products"
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")


def repo_name(value: str) -> str:
    if not NAME.match(value) or ".." in value:
        raise argparse.ArgumentTypeError(f"リポジトリの名前に使えない：{value!r}")
    return value


def build(request: Path, title: str, name: str, out: Path) -> dict[str, object]:
    repo, home = out / name, out / "home"  # GitHub のリポジトリの名前は、このフォルダの名前になる
    started = time.monotonic()
    args = ["feature", "--request", str(request), "--id", "F001", "--title", title, "--repo", str(repo)]
    code = runner_main([*args, "--home", str(home), "--new", "--github"])
    pat = read_secret(GITHUB_PAT_SERVICE)
    owner = GitHub("-", "-", pat).login()
    gh = GitHub(owner, name, pat)
    store = StateStore(home / "state.db")
    tasks = []
    for t in store.tasks():
        p = store.progress(t.task_id)
        try:
            pr = gh.pull(p.pr_number) if p.pr_number else {}
        except GitHubError:
            pr = {}
        tasks.append(
            {
                "task_id": t.task_id,
                "status": t.status,
                "pr": p.pr_number,
                "merged": bool(pr.get("merged")),
                "reason": p.reason,
            }
        )
    return {
        "done": code == 0 and all(t["status"] == "done" for t in tasks),
        "repo": f"https://github.com/{owner}/{name}",
        "exit_code": code,
        "minutes": round((time.monotonic() - started) / 60, 1),
        "cost_usd": round(sum(r.cost_usd or 0 for r in store.runs()), 2),
        "tasks": tasks,
    }


def main(argv: list[str], out_root: Path = OUT_ROOT) -> int:
    parser = argparse.ArgumentParser(prog="try_product.py")
    parser.add_argument("--request", type=Path, required=True, help="要求書（md）")
    parser.add_argument("--title", required=True, help="機能の題")
    parser.add_argument("--name", type=repo_name, required=True, help="作る GitHub のリポジトリの名前")
    args = parser.parse_args(argv)
    out = out_root / args.name
    if out.exists():
        out_root.mkdir(parents=True, exist_ok=True)
        (out_root / f"{args.name}-refused.txt").write_text(
            f"{out} がもうある。消さないので、作らずに止めた\n", encoding="utf-8"
        )
        return 2
    out.mkdir(parents=True)
    try:
        result = build(args.request.resolve(), args.title, args.name, out)
    except BaseException:
        (out / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        (out / "summary.json").write_text(json.dumps({"done": False, "stopped": "error.txt を見る"}), encoding="utf-8")
        return 1
    (out / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["done"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
