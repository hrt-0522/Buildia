"""M4 の確かめ：Mac で、本物の GitHub と本物の役で、タスクを詳細設計から main へのマージまで動かす。利用枠を使う。

  uv run python tools/try_task.py > runs/M4-try.log 2>&1

試しのプロダクトのリポジトリ（private、名前は baton-trial-<日時>）を PAT で作り、2 つのタスクを同時に動かす。
- T1：本物の役（詳細設計役・テスト作成役・実装役）で「掛け算を足す」。main にマージされれば合格
- T2：作り物の役で、実装役がわざと同じ間違いを書き続ける。同じ CI の失敗が 2 回続いて、人の確認待ちで止まれば合格

結果はすべて runs/M4-try/ に残す。
  checks.json   合否と、確かめたこと（リポジトリの URL も）
  error.txt     途中で止まったときの、止まった場所（traceback）
  home/         ランナーの状態（state.db、runs/、runner.log）。画面で見るなら：
                uv run python -m application_creator.server serve --home runs/M4-try/home --port <空いているポート>
"""

import json
import logging
import subprocess
import sys
import time
import traceback
from pathlib import Path

from application_creator.adapters import egress
from application_creator.adapters.github import GitHub
from application_creator.adapters.images import build_product_image, ensure_agent_image
from application_creator.adapters.keychain import CLAUDE_TOKEN_SERVICE, GITHUB_PAT_SERVICE, read_secret
from application_creator.adapters.state import StateStore
from application_creator.core.models import FakeAction
from application_creator.core.plan import Plan, TaskSpec
from application_creator.roles import standard_task
from application_creator.runner.executors import DockerExecutor
from application_creator.runner.loop import Runner

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M4-try"
TEST_COMMAND = "python -m pytest -q -p no:cacheprovider"

FILES = {
    "README.md": "# Application Creator の試し（M4）\n\nApplication Creator が作る、試しのプロダクト。\n",
    ".gitignore": "__pycache__/\n.pytest_cache/\n",
    "pyproject.toml": (
        '[project]\nname = "calc"\nversion = "0.0.0"\n\n'
        '[tool.pytest.ini_options]\npythonpath = ["src"]\ntestpaths = ["tests"]\n'
    ),
    "src/calc.py": '"""小さな計算。"""\n\n\ndef add(a: int, b: int) -> int:\n    return a + b\n',
    "tests/test_add.py": "from calc import add\n\n\ndef test_add() -> None:\n    assert add(1, 2) == 3\n",
    ".baton/Dockerfile": "ARG BASE\nFROM ${BASE}\nUSER root\nRUN pip install --no-cache-dir pytest\nUSER agent\n",
    ".github/workflows/ci.yml": (
        "name: ci\non:\n  pull_request:\n  push:\n    branches: [main]\npermissions:\n  contents: read\n"
        "jobs:\n  test:\n    runs-on: ubuntu-24.04\n    steps:\n"
        "      - uses: actions/checkout@v5\n"
        "      - uses: actions/setup-python@v6\n        with:\n          python-version: '3.12'\n"
        "      - run: pip install pytest\n"
        f"      - run: {TEST_COMMAND}\n"
    ),
}

T1 = standard_task(
    task_id="T1",
    title="掛け算を足す",
    requirement=(
        "src/calc.py に mul(a, b) を足す。a と b の積を返す。\n"
        "- 引数は int か float。どちらかがそれ以外（bool も含む）なら TypeError を出す\n"
        "- 0・負の数・小数でも正しく動く"
    ),
    test_command=TEST_COMMAND,
)

WRONG_SUB = FILES["src/calc.py"] + "\n\ndef sub(a: int, b: int) -> int:\n    return a + b\n"
SUB_TEST = "from calc import sub\n\n\ndef test_sub() -> None:\n    assert sub(5, 3) == 2\n"


def unfixable() -> TaskSpec:
    """実装役（作り物）が、毎回同じ間違いを書く。"""
    base = standard_task(
        task_id="T2", title="引き算を足す", requirement="sub(a, b) は a - b を返す。", test_command=TEST_COMMAND
    )
    scripts = {
        "design": [FakeAction(kind="write", path="docs/baton/tasks/T2/design.md", content="# 設計\n\nsub を足す。\n")],
        "tests": [FakeAction(kind="write", path="tests/test_sub.py", content=SUB_TEST)],
        "implement": [FakeAction(kind="write", path="src/calc.py", content=WRONG_SUB)],
    }
    nodes = [n.model_copy(update={"fake_script": scripts[n.name]}) if n.name in scripts else n for n in base.nodes]
    return base.model_copy(update={"nodes": nodes})


def git(cwd: Path, *args: str, env: dict[str, str] | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True).stdout


def make_repo(gh: GitHub) -> Path:
    gh.create_repo(gh.repo, "Application Creator の試し（M4）。Application Creator が自動で作った")
    repo = OUT / "repo"
    for rel, text in FILES.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    ident = ["-c", "user.name=application-creator", "-c", "user.email=application-creator@localhost"]
    git(repo, "init", "-q", "-b", "main")
    git(repo, *ident, "add", "-A")
    git(repo, *ident, "commit", "-q", "-m", "chore: 試しのプロダクトの土台")
    git(repo, "remote", "add", "origin", gh.url)
    for _ in range(10):  # 作った直後のリポジトリは、push を受けるまで少しかかることがある
        try:
            gh.push(repo, "main")
            break
        except subprocess.CalledProcessError:
            time.sleep(3)
    else:
        gh.push(repo, "main")
    return repo


def try_once() -> dict[str, object]:
    pat = read_secret(GITHUB_PAT_SERVICE)
    claude = read_secret(CLAUDE_TOKEN_SERVICE)
    owner = GitHub("", "", pat).login()
    name = time.strftime("baton-trial-%Y%m%d-%H%M%S")
    gh = GitHub(owner, name, pat)
    repo = make_repo(gh)

    base = ensure_agent_image(install_sdk=True, install_emulator=False)
    network = egress.ensure(base)  # 本物の役は、通信を絞るネットワークの中でだけ動かす（#145）
    image = build_product_image(repo, base=base)

    home = OUT / "home"
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="M4-try", tasks=[T1, unfixable()]))
    started = time.monotonic()
    Runner(
        store=store,
        repo=repo,
        home=home,
        executor=DockerExecutor(image, claude, egress_network=network),
        forge=gh,
        poll_s=15,
    ).run()

    states = {t.task_id: t.status for t in store.tasks()}
    p1, p2 = store.progress("T1"), store.progress("T2")
    gh.fetch(repo)
    main_calc = git(repo, "show", "origin/main:src/calc.py")
    t1_issue = gh.issue(p1.issue_number) if p1.issue_number else {}
    t1_pr = gh.pull(p1.pr_number) if p1.pr_number else {}
    t2_comments = gh.comments(p2.issue_number) if p2.issue_number else []
    runs = [
        {"run_id": r.run_id, "verdict": r.verdict, "duration_s": r.duration_s, "cost_usd": r.cost_usd}
        for r in store.runs()
    ]
    return {
        "repo": f"https://github.com/{owner}/{name}",
        "minutes": round((time.monotonic() - started) / 60, 1),
        "checks": {
            "T1 が終わった": states.get("T1") == "done",
            "T1 の PR がマージされた": bool(t1_pr.get("merged")),
            "main に mul が入った": "def mul" in main_calc,
            "T1 の Issue が閉じた": t1_issue.get("state") == "closed",
            "T2 は人の確認待ちで止まった": states.get("T2") == "waiting_human",
            # CI のテストの失敗（pytest）が 2 回続いたこと。GitHub との通信の失敗で止まったのではない
            "T2 は同じテストの失敗が 2 回続いたから止まった": "同じ失敗が 2 回続いた（test）" in p2.reason,
            "T2 の Issue に理由が書かれた": any("人の確認待ち" in c.get("body", "") for c in t2_comments),
            "main に T2 の間違いは入っていない": "def sub" not in main_calc,
        },
        "t2_reason": p2.reason,
        "runs": runs,
        "metrics": store.metrics_by_role(),
    }


def main() -> int:
    subprocess.run(["rm", "-rf", str(OUT)], check=True)
    (OUT / "home").mkdir(parents=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(OUT / "home" / "runner.log", encoding="utf-8"), logging.StreamHandler()],
    )
    try:
        result = try_once()
    except Exception:
        (OUT / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        (OUT / "checks.json").write_text(
            json.dumps({"passed": False, "stopped": "error.txt を見る"}, ensure_ascii=False)
        )
        return 1
    checks = result["checks"]
    assert isinstance(checks, dict)
    result = {"passed": all(checks.values()), **result}
    (OUT / "checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
