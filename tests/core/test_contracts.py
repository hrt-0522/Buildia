"""プロダクトの約束の土台（M14、#116、基本設計書 11.6 節）：観測と API の約束のテストと、文書の鮮度の検査。

土台役は、約束の検査のワークフロー（baton-contracts）のひな形を写して BATON_FILL だけを埋め、Collector の設定を
そのまま写し、project.json に contract_command を書く。形の検査（project-check）が、それをプログラムで確かめる。
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from application_creator.adapters import collector
from application_creator.core.feature import (
    COLLECTOR_FILE,
    CONTRACTS_WORKFLOW,
    PROJECT_FILE,
    SIGNALS_WORKFLOW,
    ProjectInfo,
    collector_template,
    contracts_template,
    freshness_job,
    signals_template,
)
from application_creator.core.validators import validate
from application_creator.roles import foundation_prompt_values, instructions
from tests.helpers import foundation_files, write_foundation


def edit_project(root: Path, **values: str) -> None:
    data = json.loads((root / PROJECT_FILE).read_text(encoding="utf-8"))
    data.update(values)
    (root / PROJECT_FILE).write_text(json.dumps(data), encoding="utf-8")


# 形の検査


def test_a_complete_foundation_passes(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    assert validate("project", tmp_path, PROJECT_FILE) == []


def test_the_project_has_a_contract_command() -> None:
    assert ProjectInfo.model_validate({"test_command": "t", "contract_command": "c"}).contract_command == "c"
    assert ProjectInfo.model_validate({"test_command": "t"}).contract_command == ""


def test_a_new_product_needs_a_contract_command(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    edit_project(tmp_path, contract_command="")
    assert any("contract_command" in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_the_contracts_workflow_must_exist(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    (tmp_path / CONTRACTS_WORKFLOW).unlink()
    assert any(CONTRACTS_WORKFLOW in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_the_contracts_tool_step_must_be_filled_in(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    (tmp_path / CONTRACTS_WORKFLOW).write_text(contracts_template(), encoding="utf-8")
    problems = validate("project", tmp_path, PROJECT_FILE)
    assert any(CONTRACTS_WORKFLOW in p and "BATON_FILL" in p for p in problems)


def test_the_freshness_job_must_be_kept_as_it_is(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    path = tmp_path / CONTRACTS_WORKFLOW
    path.write_text(path.read_text(encoding="utf-8").replace("exit 1", "exit 0"), encoding="utf-8")
    assert any("freshness" in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_the_collector_config_must_exist(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    (tmp_path / COLLECTOR_FILE).unlink()
    assert any(COLLECTOR_FILE in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_the_collector_config_must_be_the_template(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    path = tmp_path / COLLECTOR_FILE
    path.write_text(path.read_text(encoding="utf-8").replace("limit_mib: 200", "limit_mib: 2000"), encoding="utf-8")
    assert any(COLLECTOR_FILE in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_an_adopted_product_is_not_forced_to_add_the_contracts(tmp_path: Path) -> None:
    """取り込んだリポジトリは、アプリのコードに観測を足すかを持ち主が決める（Dependabot と同じ。11.3 節）。"""
    write_foundation(tmp_path)
    edit_project(tmp_path, contract_command="")
    (tmp_path / CONTRACTS_WORKFLOW).unlink()
    (tmp_path / COLLECTOR_FILE).unlink()
    assert validate("project_adopted", tmp_path, PROJECT_FILE) == []


def test_an_adopted_product_that_adds_the_contracts_is_checked_the_same_way(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    (tmp_path / CONTRACTS_WORKFLOW).write_text(contracts_template(), encoding="utf-8")
    assert any("BATON_FILL" in p for p in validate("project_adopted", tmp_path, PROJECT_FILE))
    write_foundation(tmp_path)
    (tmp_path / COLLECTOR_FILE).unlink()
    assert any(COLLECTOR_FILE in p for p in validate("project_adopted", tmp_path, PROJECT_FILE))


# ひな形


def test_the_freshness_job_is_the_end_of_the_template() -> None:
    template = contracts_template()
    assert template.endswith(freshness_job())
    assert freshness_job().startswith("  freshness:")
    assert "BATON_FILL" not in freshness_job()


def workflow(text: str) -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(text)
    return loaded


def test_the_contracts_job_runs_the_contract_command() -> None:
    jobs = workflow(contracts_template())["jobs"]
    assert ".contract_command" in jobs["contracts"]["steps"][-1]["run"]
    assert set(jobs) == {"contracts", "freshness"}


def test_the_pr_body_reaches_the_script_through_env_only() -> None:
    """テンプレートの注入を防ぐ：本文などの値は env で渡し、run の中に ${{ }} を書かない。"""
    for job in workflow(contracts_template())["jobs"].values():
        for step in job["steps"]:
            assert "${{" not in step.get("run", "")


def test_actions_are_pinned_by_commit() -> None:
    for text in (contracts_template(), signals_template()):
        for job in workflow(text)["jobs"].values():
            for step in job["steps"]:
                if "uses" in step:
                    assert len(step["uses"].split("@", 1)[1]) == 40, step["uses"]


def test_the_collector_template_is_the_one_application_creator_uses() -> None:
    assert collector.config_text() == collector_template()
    loaded = yaml.safe_load(collector_template())
    assert loaded["receivers"]["otlp"]["protocols"]["http"]["endpoint"] == "0.0.0.0:4318"
    assert loaded["service"]["pipelines"]["traces"]["processors"] == ["memory_limiter", "batch"]
    assert loaded["exporters"]["file/traces"]["format"] == "json"


def test_the_foundation_role_gets_the_templates_and_rules() -> None:
    values = foundation_prompt_values()
    assert values["contracts_workflow"] == contracts_template()
    assert values["collector_config"] == collector_template()
    text = instructions("foundation", feature_id="F001", title="t", request="r", **values)
    for needle in (CONTRACTS_WORKFLOW, COLLECTOR_FILE, "contract_command", "OTEL_EXPORTER_OTLP_ENDPOINT"):
        assert needle in text
    for needle in ("gen_ai.evaluation.result", "service.name", "api/openapi.json", "application/problem+json"):
        assert needle in text


def test_an_adopted_foundation_is_told_the_contracts_are_optional() -> None:
    assert foundation_prompt_values(adopted=True)["contracts_step"] != foundation_prompt_values()["contracts_step"]


def filled(root: Path) -> None:
    for rel in (SIGNALS_WORKFLOW, CONTRACTS_WORKFLOW):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(foundation_files()[rel], encoding="utf-8")


def tool(name: str) -> str:
    return str(Path(sys.executable).parent / name)


def test_the_filled_templates_pass_actionlint(tmp_path: Path) -> None:
    filled(tmp_path)
    paths = [str(tmp_path / SIGNALS_WORKFLOW), str(tmp_path / CONTRACTS_WORKFLOW)]
    done = subprocess.run([tool("actionlint"), *paths], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr


def test_the_filled_templates_pass_zizmor(tmp_path: Path) -> None:
    filled(tmp_path)
    done = subprocess.run(
        [tool("zizmor"), "--offline", str(tmp_path / ".github" / "workflows")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr


# 文書の鮮度の台本（ひな形の freshness の job の run を、そのまま一時の git のリポジトリで動かす）


def freshness_script() -> str:
    steps = workflow(contracts_template())["jobs"]["freshness"]["steps"]
    script: str = steps[-1]["run"]
    return script


IDENT = ["-c", "user.name=t", "-c", "user.email=t@example.com"]


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *IDENT, *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root / "src").mkdir()
    (root / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
    (root / "docs").mkdir()
    (root / "docs" / "design.md").write_text("# 設計\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    return root


def change(root: Path, files: dict[str, str]) -> str:
    """ブランチを切って変え、向け先（main）のコミットを返す。"""
    base = git(root, "rev-parse", "HEAD")
    git(root, "switch", "-q", "-c", "feature/x")
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "change")
    return base


def fresh(root: Path, base: str, body: str = "", head_ref: str = "feature/x") -> subprocess.CompletedProcess[str]:
    env = os.environ | {"BASE_SHA": base, "HEAD_REF": head_ref, "PR_BODY": body}
    return subprocess.run(
        ["bash", "-c", freshness_script()], cwd=root, env=env, capture_output=True, text=True, check=False
    )


def test_a_code_change_without_docs_fails(repo: Path) -> None:
    base = change(repo, {"src/app.py": "x = 2\n"})
    done = fresh(repo, base)
    assert done.returncode == 1
    assert "src/app.py" in done.stdout


def test_a_code_change_with_docs_passes(repo: Path) -> None:
    base = change(repo, {"src/app.py": "x = 2\n", "docs/design.md": "# 設計\n\n直した\n"})
    assert fresh(repo, base).returncode == 0


def test_a_code_change_with_a_reason_in_the_body_passes(repo: Path) -> None:
    base = change(repo, {"src/app.py": "x = 2\n"})
    assert fresh(repo, base, "直したこと\r\n\r\n文書の変更なし：名前を変えただけ\r\n").returncode == 0


def test_the_reason_must_not_be_empty(repo: Path) -> None:
    base = change(repo, {"src/app.py": "x = 2\n"})
    assert fresh(repo, base, "文書の変更なし：\n").returncode == 1


@pytest.mark.parametrize(
    "files",
    [
        {"tests/test_app.py": "def test_x() -> None: ...\n"},
        {"README.md": "# 説明\n"},
        {".github/workflows/ci.yml": "on: [push]\n"},
        {".baton/Dockerfile": "FROM x\n"},
    ],
)
def test_changes_without_code_pass(repo: Path, files: dict[str, str]) -> None:
    base = change(repo, files)
    assert fresh(repo, base).returncode == 0


def test_dependabot_updates_are_not_checked(repo: Path) -> None:
    base = change(repo, {"requirements.txt": "x==2\n"})
    assert fresh(repo, base, head_ref="dependabot/pip/x-2").returncode == 0
