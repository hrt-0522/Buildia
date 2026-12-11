"""AI を使うプロダクトの評価の土台（M16、#118、基本設計書 11.7 節）。

基本設計書でプロダクトが AI のモデルを使うと決めたら、土台役は project.json に `uses_ai` と `eval_command` を書き、
評価の問題のセット（evals/suite.json）・基準（evals/baseline.json）・比べる台本（.baton/evals_compare.py）・
回帰のワークフロー（.github/workflows/baton-evals.yml）を置く。形の検査（project-check）がそれを確かめる。
比べる台本とワークフローの比べる・Issue を立てる部分は、ひな形のまま（合否はプログラムが決める）。
"""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from application_creator.core.feature import PROJECT_FILE, ProjectInfo
from application_creator.core.fingerprint import eval_fingerprint, slo_fingerprint
from application_creator.core.improvement import SIGNAL_LABEL, eval_of
from application_creator.core.product_evals import (
    EVAL_BASELINE,
    EVAL_RESULTS,
    EVAL_SUITE,
    EVALS_COMPARE,
    EVALS_WORKFLOW,
    EvalBaseline,
    EvalResult,
    EvalSuite,
    evals_compare_script,
    evals_fixed_part,
    evals_template,
)
from application_creator.core.validators import validate
from application_creator.roles import foundation_prompt_values, instructions
from tests.helpers import write_ai_foundation, write_foundation

SUITE: dict[str, Any] = {
    "name": "labels",
    "version": 1,
    "cases": [
        {"id": "c1", "input": "とても良い", "expected": "positive"},
        {"id": "c2", "input": "ひどい", "expected": "negative"},
    ],
}


def record(case: str, name: str, value: float, kind: str = "machine", model: str = "stub") -> dict[str, Any]:
    return {
        "event": "gen_ai.evaluation.result",
        "case": case,
        "attributes": {
            "gen_ai.evaluation.name": name,
            "gen_ai.evaluation.score.value": value,
            "gen_ai.evaluation.score.label": "pass" if value >= 1 else "fail",
            "gen_ai.request.model": model,
            "app_creator.evaluator.kind": kind,
        },
    }


# 形（JSON Schema の元）


def test_the_project_says_whether_the_product_uses_ai() -> None:
    info = ProjectInfo.model_validate({"test_command": "t"})
    assert (info.uses_ai, info.eval_command) == (False, "")
    info = ProjectInfo.model_validate({"test_command": "t", "uses_ai": True, "eval_command": "python evals/run.py"})
    assert info.uses_ai
    assert info.eval_command


def test_a_suite_has_versioned_cases_with_expected_or_criteria() -> None:
    assert EvalSuite.model_validate(SUITE).version == 1
    with pytest.raises(ValidationError, match=""):
        EvalSuite.model_validate({**SUITE, "cases": [{"id": "c1", "input": "x"}]})
    with pytest.raises(ValidationError, match=""):
        EvalSuite.model_validate({**SUITE, "cases": [SUITE["cases"][0], SUITE["cases"][0]]})
    with pytest.raises(ValidationError, match=""):
        EvalSuite.model_validate({**SUITE, "version": 0})
    criteria = {"id": "c3", "input": "x", "criteria": ["敬語で答える"]}
    assert EvalSuite.model_validate({**SUITE, "cases": [criteria]}).cases[0].criteria


def test_a_result_line_is_a_gen_ai_evaluation_result() -> None:
    line = EvalResult.model_validate(record("c1", "exact_match", 1.0))
    assert line.event == "gen_ai.evaluation.result"
    with pytest.raises(ValidationError, match=""):
        EvalResult.model_validate({**record("c1", "exact_match", 1.0), "event": "something"})
    with pytest.raises(ValidationError, match=""):
        EvalResult.model_validate(record("c1", "Exact Match", 1.0))


def test_a_baseline_keeps_scores_per_model() -> None:
    base = EvalBaseline.model_validate(
        {"suite_version": 1, "suite_sha256": "0" * 64, "tolerance": 0.05, "models": {"stub": {"exact_match": 1.0}}}
    )
    assert base.models["stub"]["exact_match"] == 1.0
    with pytest.raises(ValidationError, match=""):
        EvalBaseline.model_validate({"suite_version": 1, "suite_sha256": "x", "models": {"stub": {"a": 1.0}}})


# 比べる台本（.baton/evals_compare.py。標準ライブラリだけで動く）


@pytest.fixture
def product(tmp_path: Path) -> Path:
    (tmp_path / "evals").mkdir()
    (tmp_path / EVAL_SUITE).write_text(json.dumps(SUITE, ensure_ascii=False), encoding="utf-8")
    (tmp_path / ".baton").mkdir()
    (tmp_path / EVALS_COMPARE).write_text(evals_compare_script(), encoding="utf-8")
    return tmp_path


def results(root: Path, lines: list[dict[str, Any]]) -> None:
    text = "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines)
    (root / EVAL_RESULTS).write_text(text, encoding="utf-8")


def compare(root: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", EVALS_COMPARE, *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **env},
    )


def good(root: Path, value: float = 1.0) -> None:
    results(root, [record("c1", "exact_match", 1.0), record("c2", "exact_match", value)])


def test_the_baseline_is_written_from_the_results(product: Path) -> None:
    good(product)
    done = compare(product, "baseline")
    assert done.returncode == 0, done.stderr
    base = EvalBaseline.model_validate_json((product / EVAL_BASELINE).read_text(encoding="utf-8"))
    assert base.suite_version == 1
    assert base.models == {"stub": {"exact_match": 1.0}}
    assert base.suite_sha256 == compare(product, "hash").stdout.strip()


def test_the_same_scores_pass(product: Path) -> None:
    good(product)
    compare(product, "baseline")
    done = compare(product, "check")
    assert done.returncode == 0, done.stdout + done.stderr


def test_a_drop_beyond_the_tolerance_is_a_regression(product: Path, tmp_path: Path) -> None:
    good(product)
    compare(product, "baseline")
    good(product, 0.0)
    out = tmp_path / "github_output"
    done = compare(product, "check", GITHUB_OUTPUT=str(out))
    assert done.returncode == 1
    assert "exact_match" in done.stdout
    assert out.read_text(encoding="utf-8").strip() == "regressed=exact_match"


def test_a_small_drop_within_the_tolerance_passes(product: Path) -> None:
    good(product)
    compare(product, "baseline", "--tolerance", "0.3")
    good(product, 0.0)
    assert compare(product, "check").returncode == 1
    results(product, [record("c1", "exact_match", 1.0), record("c2", "exact_match", 0.6)])
    assert compare(product, "check").returncode == 0


def test_llm_judge_scores_are_reference_only(product: Path) -> None:
    """LLM の採点役の点は参考。基準にも入れず、下がっても落とさない（合否はプログラムが決める）。"""
    lines = [record("c1", "exact_match", 1.0), record("c2", "exact_match", 1.0)]
    results(product, [*lines, record("c1", "fluency", 5.0, "llm_judge"), record("c2", "fluency", 5.0, "llm_judge")])
    compare(product, "baseline")
    base = json.loads((product / EVAL_BASELINE).read_text(encoding="utf-8"))
    assert base["models"]["stub"] == {"exact_match": 1.0}
    results(product, [*lines, record("c1", "fluency", 1.0, "llm_judge"), record("c2", "fluency", 1.0, "llm_judge")])
    done = compare(product, "check")
    assert done.returncode == 0, done.stdout
    assert "参考" in done.stdout


def test_every_case_must_be_scored(product: Path) -> None:
    good(product)
    compare(product, "baseline")
    results(product, [record("c1", "exact_match", 1.0)])
    done = compare(product, "check")
    assert done.returncode == 2
    assert "c2" in done.stdout


def test_a_changed_suite_needs_a_new_version_and_baseline(product: Path) -> None:
    """一度使った問題のセットは書き換えない。変えたら版を上げ、基準を作り直す。"""
    good(product)
    compare(product, "baseline")
    changed = {**SUITE, "cases": [*SUITE["cases"][:1], {**SUITE["cases"][1], "expected": "neutral"}]}
    (product / EVAL_SUITE).write_text(json.dumps(changed, ensure_ascii=False), encoding="utf-8")
    done = compare(product, "check")
    assert done.returncode == 2
    assert "基準" in done.stdout


def test_a_model_without_a_baseline_is_not_compared(product: Path) -> None:
    """役のコンテナと鍵の無い CI は作り物のモデルで動く。本物のモデルの基準は、人が確かめて足すまで比べない。"""
    good(product)
    compare(product, "baseline")
    results(
        product, [record("c1", "exact_match", 0.0, model="real-1"), record("c2", "exact_match", 0.0, model="real-1")]
    )
    done = compare(product, "check")
    assert done.returncode == 0
    assert "real-1" in done.stdout


def test_broken_results_are_not_a_pass(product: Path) -> None:
    good(product)
    compare(product, "baseline")
    (product / EVAL_RESULTS).write_text("not json\n", encoding="utf-8")
    assert compare(product, "check").returncode == 2
    (product / EVAL_RESULTS).unlink()
    assert compare(product, "check").returncode == 2


def test_the_script_uses_the_standard_library_only() -> None:
    imports = [line for line in evals_compare_script().splitlines() if line.startswith(("import ", "from "))]
    assert imports
    for line in imports:
        module = line.split()[1].split(".")[0]
        assert module in sys.stdlib_module_names or module == "__future__", line


# 形の検査（project-check）


def test_a_complete_ai_foundation_passes(tmp_path: Path) -> None:
    write_ai_foundation(tmp_path)
    assert validate("project", tmp_path, PROJECT_FILE) == []


def test_a_product_without_ai_is_not_affected(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    assert validate("project", tmp_path, PROJECT_FILE) == []
    assert not (tmp_path / EVALS_WORKFLOW).exists()


def edit_project(root: Path, **values: object) -> None:
    data = json.loads((root / PROJECT_FILE).read_text(encoding="utf-8"))
    data.update(values)
    (root / PROJECT_FILE).write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("missing", [EVAL_SUITE, EVAL_BASELINE, EVALS_COMPARE, EVALS_WORKFLOW])
def test_an_ai_product_needs_every_piece(tmp_path: Path, missing: str) -> None:
    write_ai_foundation(tmp_path)
    (tmp_path / missing).unlink()
    assert any(missing in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_an_ai_product_needs_an_eval_command(tmp_path: Path) -> None:
    write_ai_foundation(tmp_path)
    edit_project(tmp_path, eval_command="")
    assert any("eval_command" in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_the_compare_script_and_the_fixed_steps_must_be_the_template(tmp_path: Path) -> None:
    write_ai_foundation(tmp_path)
    script = tmp_path / EVALS_COMPARE
    script.write_text(script.read_text(encoding="utf-8").replace("return 1", "return 0"), encoding="utf-8")
    assert any(EVALS_COMPARE in p for p in validate("project", tmp_path, PROJECT_FILE))
    write_ai_foundation(tmp_path)
    flow = tmp_path / EVALS_WORKFLOW
    flow.write_text(flow.read_text(encoding="utf-8").replace("exit 1", "exit 0"), encoding="utf-8")
    assert any(EVALS_WORKFLOW in p for p in validate("project", tmp_path, PROJECT_FILE))
    flow.write_text(evals_template(), encoding="utf-8")
    assert any("BATON_FILL" in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_the_baseline_must_match_the_suite(tmp_path: Path) -> None:
    write_ai_foundation(tmp_path)
    suite = json.loads((tmp_path / EVAL_SUITE).read_text(encoding="utf-8"))
    suite["cases"][0]["expected"] = "別の答え"
    (tmp_path / EVAL_SUITE).write_text(json.dumps(suite, ensure_ascii=False), encoding="utf-8")
    assert any(EVAL_BASELINE in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_a_broken_suite_is_reported(tmp_path: Path) -> None:
    write_ai_foundation(tmp_path)
    (tmp_path / EVAL_SUITE).write_text(json.dumps({"name": "x", "version": 1, "cases": []}), encoding="utf-8")
    assert any(EVAL_SUITE in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_an_adopted_repository_is_not_forced(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    edit_project(tmp_path, uses_ai=True)
    assert validate("project_adopted", tmp_path, PROJECT_FILE) == []


def test_an_adopted_repository_that_adds_evals_is_checked_the_same_way(tmp_path: Path) -> None:
    write_ai_foundation(tmp_path)
    (tmp_path / EVALS_COMPARE).unlink()
    assert any(EVALS_COMPARE in p for p in validate("project_adopted", tmp_path, PROJECT_FILE))


# ひな形のワークフロー


def workflow() -> Any:
    return yaml.safe_load(evals_template())


def test_the_workflow_runs_on_pr_main_and_schedule() -> None:
    on = workflow()[True]  # YAML の on は True として読まれる
    assert set(on) == {"pull_request", "push", "schedule", "workflow_dispatch"}
    assert workflow()["permissions"] == {"contents": "read"}
    steps = workflow()["jobs"]["evals"]["steps"]
    assert ".eval_command" in steps[-2]["run"]
    assert EVALS_COMPARE in steps[-1]["run"]


def test_only_the_report_job_may_write_issues_and_not_for_prs() -> None:
    report = workflow()["jobs"]["report"]
    assert report["permissions"] == {"issues": "write"}
    assert "pull_request" in report["if"]
    assert "failure()" in report["if"]


def test_the_fixed_part_is_the_end_of_the_template() -> None:
    assert evals_template().endswith(evals_fixed_part())
    assert "BATON_FILL" not in evals_fixed_part()
    assert "BATON_FILL" in evals_template()


def test_values_reach_scripts_through_env_only() -> None:
    for job in workflow()["jobs"].values():
        for step in job["steps"]:
            assert "${{" not in step.get("run", ""), "外から来た値は env で渡す（式の注入を防ぐ）"


def test_actions_are_pinned_by_commit() -> None:
    for job in workflow()["jobs"].values():
        for step in job["steps"]:
            if "uses" in step:
                assert len(step["uses"].split("@", 1)[1]) == 40, step["uses"]


def tool(name: str) -> str:
    return str(Path(sys.executable).parent / name)


def test_the_filled_template_passes_actionlint_and_zizmor(tmp_path: Path) -> None:
    write_ai_foundation(tmp_path)
    done = subprocess.run(
        [tool("actionlint"), str(tmp_path / EVALS_WORKFLOW)], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stdout + done.stderr
    flows = tmp_path / ".github" / "workflows"
    for other in flows.iterdir():
        if other.name != Path(EVALS_WORKFLOW).name:
            other.unlink()
    done = subprocess.run([tool("zizmor"), "--offline", str(flows)], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr


# Issue を立てる（report の job の run を、作り物の gh で動かす）


@pytest.fixture
def fake_gh(tmp_path: Path) -> Path:
    """gh の作り物：呼ばれた引数を NUL で区切って書く。開いている Issue の問い合わせには、何も無いと答える。"""
    log = tmp_path / "gh.log"
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text(f"#!/bin/sh\nfor a in \"$@\"; do printf '%s\\0' \"$a\"; done >> {log}\nprintf '\\036' >> {log}\n")
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    return log


def report_script() -> str:
    return str(workflow()["jobs"]["report"]["steps"][-1]["run"])


def run_report(tmp_path: Path, regressed: str) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
        "GH_TOKEN": "x",
        "REPO": "owner/app",
        "RUN_ID": "4242",
        "REGRESSED": regressed,
    }
    return subprocess.run(["bash", "-c", report_script()], env=env, capture_output=True, text=True, check=False)


def created(log: Path) -> dict[str, str]:
    """作り物の gh の記録から、Issue を立てた呼び出しの -f の値。"""
    for call in log.read_text(encoding="utf-8").split("\x1e"):
        args = [a for a in call.split("\0") if a]
        if args[:2] == ["api", "repos/owner/app/issues"]:
            return dict(args[i + 1].split("=", 1) for i, a in enumerate(args) if a == "-f")
    raise AssertionError("Issue を立てていない")


def test_a_regression_files_a_marked_issue(tmp_path: Path, fake_gh: Path) -> None:
    done = run_report(tmp_path, "exact_match,format")
    assert done.returncode == 0, done.stderr
    issue = created(fake_gh)
    assert issue["title"] == "評価が基準より悪くなった"
    assert issue["labels[]"] == SIGNAL_LABEL
    assert eval_of(issue["body"]) == ["exact_match", "format"]
    assert "<!-- baton-run: 4242 -->" in issue["body"]


def test_an_eval_that_did_not_run_files_a_plain_issue(tmp_path: Path, fake_gh: Path) -> None:
    done = run_report(tmp_path, "")
    assert done.returncode == 0, done.stderr
    issue = created(fake_gh)
    assert issue["title"] == "評価が動かなかった"
    assert eval_of(issue["body"]) is None
    assert "<!-- baton-run: 4242 -->" in issue["body"]


@pytest.mark.parametrize("bad", ["../x", "a b", "$(id)", "Exact"])
def test_strange_metric_names_are_refused(tmp_path: Path, fake_gh: Path, bad: str) -> None:
    assert run_report(tmp_path, bad).returncode != 0
    assert not fake_gh.exists()


# 入口の印とフィンガープリント


def test_the_eval_mark_is_read_from_the_issue() -> None:
    assert eval_of("<!-- application-creator-eval: b,a -->") == ["a", "b"]
    assert eval_of("ふつうの Issue") is None
    assert eval_of("<!-- application-creator-eval: ../x -->") is None


def test_the_same_metrics_are_the_same_failure() -> None:
    assert eval_fingerprint(["a", "b"]).id == eval_fingerprint(["b", "a"]).id
    assert eval_fingerprint(["a"]).id != eval_fingerprint(["a", "b"]).id
    assert eval_fingerprint(["a"]).id != slo_fingerprint("a").id


# 土台役に渡すもの


def test_the_foundation_prompt_carries_the_eval_templates() -> None:
    values = foundation_prompt_values()
    assert values["evals_workflow"] == evals_template()
    assert values["evals_compare"] == evals_compare_script()
    text = instructions("foundation", feature_id="F001", title="x", **values)
    for needle in ("uses_ai", "eval_command", EVALS_WORKFLOW, EVALS_COMPARE, EVAL_SUITE, EVAL_BASELINE):
        assert needle in text


def test_the_basic_designer_decides_whether_the_product_uses_ai() -> None:
    text = instructions("basic_designer", feature_id="F001", title="x", request="r")
    assert "AI のモデル" in text
