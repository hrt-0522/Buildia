"""M5 の確かめ：Mac で、手で書いた要求書 1 つから、リポジトリの作成・複数タスク（依存あり）・main へのマージまで、
本物の役と本物の GitHub で自動で通す。利用枠を使う。

  uv run python tools/try_feature.py > runs/M5-try.log 2>&1

要求書は tools/samples/M5-request.md（ほかのものを使うなら、引数にパスを渡す）。
引数に --deliver を足すと、マージのたびに手元の配達先（常駐と同じ置き場所の Docker と Caddy）に置き、
最後に main の URL が鍵つきで開けるかも確かめる（M23 #253）。
試しのプロダクトのリポジトリ（private、名前は baton-trial-feature-<日時>）を、本物のコマンド
（python -m buildia.runner feature --new --github）で作って動かす。

結果はすべて runs/M5-try/ に残す。
  checks.json   合否と、確かめたこと（リポジトリの URL、タスク、PR、時間、利用枠）
  error.txt     途中で止まったときの、止まった場所（traceback）
  home/         ランナーの状態（state.db、runs/、runner.log）。画面で見るなら：
                uv run python -m buildia.server serve --home runs/M5-try/home --port <空いているポート>
  repo/         プロダクトのリポジトリ（main の設計物は repo/docs/baton/site/ の HTML で読める）
"""

import json
import subprocess
import sys
import time
import traceback
import urllib.request
from pathlib import Path

from buildia.adapters.delivery import DockerDelivery
from buildia.adapters.github import GitHub
from buildia.adapters.keychain import GITHUB_PAT_SERVICE, read_secret
from buildia.adapters.state import StateStore
from buildia.runner.__main__ import main as runner_main

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M5-try"
REQUEST = ROOT / "tools" / "samples" / "M5-request.md"
TITLE = "テキストを数える CLI"
DELIVERY_ROOT = Path.home() / "Private" / "Tech" / "Dev" / "buildia-home"  # 常駐（M8）と同じ置き場所


def title_of(request: Path) -> str:
    """機能の題は要求書の最初の見出しから取る（#261）。無ければ決まりの題。"""
    for line in request.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            return line[2:].strip().removeprefix("要求書：").strip() or TITLE
    return TITLE


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def on_main(repo: Path, path: str) -> bool:
    return subprocess.run(["git", "cat-file", "-e", f"origin/main:{path}"], cwd=repo, check=False).returncode == 0


def delivered(name: str, root: Path) -> dict[str, object]:
    """配達（M23 #253）：main が手元の配達先に置かれ、鍵つきで生きているかの道が 200 か。"""
    target = DockerDelivery(root)
    found = target.ledger().get(name)
    if found is None:
        return {"配達の台帳にある": False}
    request = urllib.request.Request(
        f"http://127.0.0.1:{target.host_port}/health",
        headers={"Host": f"{name}.{target.domain}", "Authorization": f"Bearer {found.token}"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=5) as response:
            ok = response.status == 200
    except OSError:
        ok = False
    return {"配達の台帳にある": True, "配達した URL が開ける": ok, "url": target.url_of(name)}


def try_once(request: Path, deliver: Path | None = None) -> dict[str, object]:
    pat = read_secret(GITHUB_PAT_SERVICE)
    owner = GitHub("-", "-", pat).login()
    name = time.strftime("baton-trial-feature-%Y%m%d-%H%M%S")
    repo, home = OUT / name, OUT / "home"
    started = time.monotonic()
    args = ["feature", "--request", str(request), "--id", "F001", "--title", title_of(request), "--repo", str(repo)]
    args += ["--home", str(home), "--new", "--github"]
    if deliver is not None:
        args += ["--deliver", str(deliver)]
    code = runner_main(args)
    minutes = round((time.monotonic() - started) / 60, 1)

    gh = GitHub(owner, name, pat)
    gh.fetch(repo)
    store = StateStore(home / "state.db")
    tasks = []
    for t in store.tasks():
        p = store.progress(t.task_id)
        pr = gh.pull(p.pr_number) if p.pr_number else {}
        issue = gh.issue(p.issue_number) if p.issue_number else {}
        spec = store.task_spec(t.task_id)
        tasks.append(
            {
                "task_id": t.task_id,
                "status": t.status,
                "deps": list(t.deps),
                "stack_on": spec.stack_on,
                "pr": p.pr_number,
                "merged": bool(pr.get("merged")),
                "issue_closed": issue.get("state") == "closed",
                "reason": p.reason,
                "notes": p.notes,
            }
        )
    expanded = [t for t in tasks if t["task_id"] != "F001"]
    docs = ["request.md", "requirements.md", "basic-design.md", "tasks.json"]
    pages = ["request.html", "requirements.html", "basic-design.html", "tasks.html"]
    workflows = git(repo, "ls-tree", "--name-only", "origin/main", ".github/workflows/").split()
    runs = [
        {"run_id": r.run_id, "verdict": r.verdict, "duration_s": r.duration_s, "cost_usd": r.cost_usd}
        for r in store.runs()
    ]
    delivery = delivered(name, deliver) if deliver is not None else {}
    url = delivery.pop("url", None)
    return {
        "repo": f"https://github.com/{owner}/{name}",
        "url": url,
        "exit_code": code,
        "minutes": minutes,
        "checks": {
            "リポジトリを作った": bool(git(repo, "rev-parse", "origin/main").strip()),
            "すべてのタスクが終わった": all(t["status"] == "done" for t in tasks),
            "計画からタスクが 2 つ以上できた": len(expanded) >= 2,
            "依存のあるタスクがある": any(t["deps"] for t in expanded),
            "すべての PR がマージされた": all(t["merged"] for t in tasks),
            "すべての Issue が閉じた": all(t["issue_closed"] for t in tasks),
            "main に要求書と設計物がある": all(on_main(repo, f"docs/baton/F001/{d}") for d in docs),
            "main に設計物の HTML がある": all(on_main(repo, f"docs/baton/site/F001/{p}") for p in pages),
            "main に土台がある（CI と project.json）": bool(workflows) and on_main(repo, "docs/baton/project.json"),
            **delivery,
        },
        "tasks": tasks,
        "runs": runs,
        "cost_usd": round(sum(r.cost_usd or 0 for r in store.runs()), 2),
        "metrics": store.metrics_by_role(),
    }


def main(argv: list[str]) -> int:
    deliver = DELIVERY_ROOT if "--deliver" in argv else None
    argv = [a for a in argv if a != "--deliver"]
    request = Path(argv[0]) if argv else REQUEST
    subprocess.run(["rm", "-rf", str(OUT)], check=True)
    OUT.mkdir(parents=True)
    try:
        result = try_once(request.resolve(), deliver)
    except BaseException:
        (OUT / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        (OUT / "checks.json").write_text(
            json.dumps({"passed": False, "stopped": "error.txt を見る"}, ensure_ascii=False), encoding="utf-8"
        )
        return 1
    checks = result["checks"]
    assert isinstance(checks, dict)
    result = {"passed": all(checks.values()), **result}
    (OUT / "checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
