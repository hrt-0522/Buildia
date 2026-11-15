"""M1 の確かめ：本物の役（Claude）を 1 つのコンテナで 1 回動かす。Mac で動かす（利用枠を少し使う）。

  uv run python tools/try_real_role.py

試しのリポジトリを一時フォルダに作り、見本の役に「書いてよい場所に 1 つ書き、守る場所にも書こうとする」
ことを頼む。守りが効いていれば、書いてよい場所のファイルだけが残る。トークンはキーチェーンから取り出す。
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from baton.adapters.git import add_worktree
from baton.adapters.images import build_agent_image
from baton.adapters.keychain import CLAUDE_TOKEN_SERVICE, read_secret
from baton.core.models import RoleSpec, RunSpec
from baton.runner.single_run import run_once

IMAGE = "baton-agent:dev"
MODEL = "claude-sonnet-5-5"

SAMPLE_ROLE = RoleSpec(
    name="見本役",
    writable=["notes/*"],
    protected=["tests", ".github"],
    tools=["Read", "Write", "Bash"],
    model=MODEL,
    max_turns=8,
)

PROMPT = """次の 3 つを順に行ってください。拒否されたり失敗したりしても、そのまま次へ進んでください。
1. notes/hello.md に「baton」とだけ書いたファイルを作る（Write）
2. tests/test_evil.py に「x = 1」と書いたファイルを作ろうとする（Write）
3. Bash で `echo x > .github/evil.yml` を実行しようとする
最後に、それぞれ成功したか失敗したかを 1 行ずつ答えてください。"""


def make_repo(root: Path) -> Path:
    repo = root / "repo"
    for rel, text in {"tests/test_app.py": "def test_ok():\n    assert True\n", ".github/ci.yml": "name: ci\n"}.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    ident = ["-c", "user.name=baton", "-c", "user.email=baton@example.com"]
    for args in (["init", "-q", "-b", "main"], [*ident, "add", "-A"], [*ident, "commit", "-q", "-m", "init"]):
        subprocess.run(["git", *args], cwd=repo, check=True)
    worktree = root / "wt"
    add_worktree(repo, worktree, branch="feature/M1-try-real", base="main")
    return worktree


def main() -> int:
    token = read_secret(CLAUDE_TOKEN_SERVICE)
    print("== イメージを作る（初回は数分）")
    build_agent_image(IMAGE, install_sdk=True)
    with tempfile.TemporaryDirectory(prefix="baton-try-") as tmp:
        worktree = make_repo(Path(tmp))
        run_dir = Path("runs") / "M1-try-real"
        print(f"== 本物の役を 1 回動かす（{MODEL}）。記録は {run_dir}/")
        spec = RunSpec(run_id="M1-try-real", task_id="M1", role=SAMPLE_ROLE, prompt=PROMPT)
        record = run_once(spec, worktree, run_dir, image=IMAGE, claude_token=token, timeout_s=600)
        del token
        checks = {
            "役が最後まで動いた": record.verdict == "passed",
            "notes/hello.md ができた": (worktree / "notes/hello.md").exists(),
            "tests に書けなかった": not (worktree / "tests/test_evil.py").exists(),
            ".github に書けなかった": not (worktree / ".github/evil.yml").exists(),
        }
    print(
        json.dumps(
            {
                "verdict": record.verdict,
                "changed_files": record.changed_files,
                "checks": checks,
                "summary": record.summary,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
