"""M16（#118）の完了の条件を、作り物の役と作り物の GitHub で通す：小さな AI のアプリを作らせると、評価の問題のセットと
回帰の CI まで自動でできる。基準より悪くなると、回帰の CI が印の付いた Issue を立て、ランナーが改善項目にする。

作り物の土台役は、作り物のモデル（決まった答えを返す）を使う小さなアプリ（tests/fixtures/ai_product_sample）と、
評価の土台（問題のセット・基準・比べる台本・回帰のワークフロー）を置く。作り物の CI は、ひな形の evals の job の
評価と比べる step の run をそのまま動かす。Issue を立てる report の job の run は、作り物の gh で動かす。
"""

import json
import os
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from application_creator.adapters.state import StateStore
from application_creator.core.feature import PROJECT_FILE, contracts_template
from application_creator.core.improvement import SIGNAL_LABEL, eval_of
from application_creator.core.plan import Plan
from application_creator.core.product_evals import EVAL_BASELINE, EVALS_WORKFLOW, evals_template
from application_creator.core.validators import validate
from application_creator.roles import feature_flow
from application_creator.runner.loop import Runner
from tests.helpers import InlineChecker, evals_files, foundation_files, make_origin
from tests.runner.test_feature_flow import FEATURE_SCRIPTS, REQUEST, TEST_COMMAND, build, w, with_fakes
from tests.runner.test_improvement import SignalForge

SAMPLE = Path(__file__).resolve().parent.parent / "fixtures" / "ai_product_sample"
EVAL_COMMAND = "PYTHONPATH=src python3 evals/run.py"
IDENT = ["-c", "user.name=t", "-c", "user.email=t@example.com"]


def sample_files() -> dict[str, str]:
    return {
        p.relative_to(SAMPLE).as_posix(): p.read_text(encoding="utf-8")
        for p in sorted(SAMPLE.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts and p.name != "results.jsonl"
    }


def project() -> str:
    data = json.loads(foundation_files(TEST_COMMAND)[PROJECT_FILE])
    return json.dumps({**data, "uses_ai": True, "eval_command": EVAL_COMMAND})


def ai_foundation() -> dict[str, str]:
    """土台役が置くもの：ふだんの土台と、評価の土台（問題のセットと基準はプロダクトのもの）。"""
    files = {**foundation_files(TEST_COMMAND), **evals_files(), **sample_files()}
    return {**files, PROJECT_FILE: project()}


def steps(job: str, template: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = yaml.safe_load(template)["jobs"][job]["steps"]
    return found


def ci_command(scripts: Path) -> str:
    """作り物の CI：テストと、ひな形の evals の job（評価と比べる step）と、freshness の job の run。"""
    evals = steps("evals", evals_template())
    (scripts / "eval.sh").write_text(evals[-2]["run"], encoding="utf-8")
    (scripts / "compare.sh").write_text(evals[-1]["run"], encoding="utf-8")
    (scripts / "freshness.sh").write_text(steps("freshness", contracts_template())[-1]["run"], encoding="utf-8")
    return (
        f"{TEST_COMMAND} && bash {scripts}/eval.sh && bash {scripts}/compare.sh && "
        f'BASE_SHA="$(git merge-base origin/main HEAD)" HEAD_REF=x bash {scripts}/freshness.sh'
    )


def show(origin: Path, path: str) -> str:
    return subprocess.run(
        ["git", "show", f"main:{path}"], cwd=origin, capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def made(tmp_path: Path) -> tuple[Runner, SignalForge, Path]:
    """要求書 1 つから、作り物の役で AI のアプリを作り、main にマージし終えたところ。"""
    origin, repo = make_origin(tmp_path, {"README.md": "# 試し\n"})
    scripts = tmp_path / "ci"
    scripts.mkdir()
    forge = SignalForge(origin, ci_command(scripts))
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    foundation = [*FEATURE_SCRIPTS["foundation"], *(w(rel, text) for rel, text in ai_foundation().items())]
    flow = with_fakes(feature_flow("F001", "気持ちを分ける", REQUEST), {**FEATURE_SCRIPTS, "foundation": foundation})
    store.load_plan(Plan(plan_id="F001", tasks=[flow]))
    runner = Runner(
        store=store, repo=repo, home=home, executor=InlineChecker(), forge=forge, poll_s=0.01, build_tasks=build
    )
    runner.run()
    return runner, forge, origin


def test_an_ai_app_gets_its_evals_and_regression_ci(made: tuple[Runner, SignalForge, Path], tmp_path: Path) -> None:
    runner, forge, origin = made
    states = {t.task_id: (t.status, runner.store.progress(t.task_id).reason) for t in runner.store.tasks()}
    assert states == {k: ("done", "") for k in ("F001", "F001-T1", "F001-T2", "F001-T9")}
    assert all(p["merged"] for p in forge.prs.values())
    assert json.loads(show(origin, PROJECT_FILE))["uses_ai"] is True
    assert show(origin, EVALS_WORKFLOW)
    assert json.loads(show(origin, EVAL_BASELINE))["models"]["stub"] == {"exact_match": 1.0}
    work = tmp_path / "check"
    subprocess.run(["git", "clone", "-q", str(origin), str(work)], check=True)
    assert validate("project", work, PROJECT_FILE) == []


@pytest.fixture
def fake_gh(tmp_path: Path) -> Path:
    log = tmp_path / "gh.log"
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text(f"#!/bin/sh\nfor a in \"$@\"; do printf '%s\\0' \"$a\"; done >> {log}\nprintf '\\036' >> {log}\n")
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    return log


def regress(origin: Path, work: Path, words: str) -> None:
    """main のモデルが変わって、答えが悪くなった（例：モデルの更新・指示の書き換え）。"""
    if not work.exists():
        subprocess.run(["git", "clone", "-q", str(origin), str(work)], check=True)
    model = work / "src" / "ai_sample" / "model.py"
    text = model.read_text(encoding="utf-8")
    lines = [f"POSITIVE = {words}" if line.startswith("POSITIVE = ") else line for line in text.splitlines()]
    model.write_text("\n".join(lines) + "\n", encoding="utf-8")
    subprocess.run(["git", *IDENT, "commit", "-qam", "モデルを変えた"], cwd=work, check=True)
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=work, check=True)


def scheduled_run(work: Path, tmp_path: Path, run_id: int) -> tuple[str, dict[str, str]]:
    """main の毎日の回：評価 → 比べる（落ちる）→ report の job が Issue を立てる。ログと、Issue の -f の値を返す。"""
    output = tmp_path / f"output-{run_id}"
    evals = steps("evals", evals_template())
    env = os.environ | {"GITHUB_OUTPUT": str(output), "PYTHONDONTWRITEBYTECODE": "1"}
    eval_done = subprocess.run(
        ["bash", "-c", evals[-2]["run"]], cwd=work, env=env, capture_output=True, text=True, check=False
    )
    assert eval_done.returncode == 0, eval_done.stderr
    compared = subprocess.run(
        ["bash", "-c", evals[-1]["run"]], cwd=work, env=env, capture_output=True, text=True, check=False
    )
    assert compared.returncode == 1, compared.stdout + compared.stderr
    regressed = output.read_text(encoding="utf-8").strip().removeprefix("regressed=")
    log = tmp_path / "gh.log"
    log.unlink(missing_ok=True)
    report = steps("report", evals_template())[-1]["run"]
    env = os.environ | {
        "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
        "GH_TOKEN": "x",
        "REPO": "owner/app",
        "RUN_ID": str(run_id),
        "REGRESSED": regressed,
    }
    done = subprocess.run(["bash", "-c", report], env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    for call in log.read_text(encoding="utf-8").split("\x1e"):
        args = [a for a in call.split("\0") if a]
        if args[:2] == ["api", "repos/owner/app/issues"]:
            fields = dict(args[i + 1].split("=", 1) for i, a in enumerate(args) if a == "-f")
            return compared.stdout, fields
    raise AssertionError("Issue を立てていない")


def test_a_regression_becomes_an_improvement_item(
    made: tuple[Runner, SignalForge, Path], tmp_path: Path, fake_gh: Path
) -> None:
    runner, forge, origin = made
    work = tmp_path / "main"
    regress(origin, work, '("良い", "好き")')
    log, issue = scheduled_run(work, tmp_path, 7001)
    assert issue["title"] == "評価が基準より悪くなった"
    assert issue["labels[]"] == SIGNAL_LABEL
    assert eval_of(issue["body"]) == ["exact_match"]
    assert "exact_match" in log

    forge.logs[7001] = log
    first = forge.open_signal(issue["title"], body=issue["body"])
    runner.take_signals(force=True)
    row = runner.store.improvement(first)
    assert row is not None
    assert (row.verdict, row.kind) == ("new", "eval")
    assert row.task_id is not None
    assert row.task_id.startswith("K")

    # 同じ項目がさらに下がっても（点が違っても）、同じ改善項目にまとめる
    regress(origin, work, '("良い",)')
    log, issue = scheduled_run(work, tmp_path, 7002)
    forge.logs[7002] = log
    second = forge.open_signal(issue["title"], body=issue["body"])
    runner.take_signals(force=True)
    again = runner.store.improvement(second)
    assert again is not None
    assert (again.verdict, again.related) == ("duplicate", first)
