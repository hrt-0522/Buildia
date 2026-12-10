"""土台役のひな形（M7、基本設計書 11.1 節）：定期の E2E とベンチマークのワークフローと、Dependabot の設定。

土台役は、ひな形の BATON_FILL の場所（プロダクトの道具を入れる手順）だけを埋める。Issue を立てる job は変えない。
形の検査（project-check）が、それをプログラムで確かめる。
"""

import json
from pathlib import Path

import pytest

from application_creator.core.feature import DEPENDABOT_FILE, PROJECT_FILE, SIGNALS_WORKFLOW, signals_template
from application_creator.core.validators import validate
from application_creator.roles import foundation_prompt_values
from tests.helpers import write_foundation


def test_a_complete_foundation_passes(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    assert validate("project", tmp_path, PROJECT_FILE) == []


@pytest.mark.parametrize("field", ["e2e_command", "bench_command"])
def test_the_project_needs_e2e_and_bench_commands(tmp_path: Path, field: str) -> None:
    write_foundation(tmp_path)
    data = json.loads((tmp_path / PROJECT_FILE).read_text(encoding="utf-8"))
    data[field] = ""
    (tmp_path / PROJECT_FILE).write_text(json.dumps(data), encoding="utf-8")
    assert any(field in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_the_signals_workflow_must_exist(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    (tmp_path / SIGNALS_WORKFLOW).unlink()
    assert any(SIGNALS_WORKFLOW in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_the_tool_steps_must_be_filled_in(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    (tmp_path / SIGNALS_WORKFLOW).write_text(signals_template(), encoding="utf-8")
    assert any("BATON_FILL" in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_the_report_job_must_be_kept_as_it_is(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    path = tmp_path / SIGNALS_WORKFLOW
    path.write_text(path.read_text(encoding="utf-8").replace("labels[]=baton", "labels[]=bug"), encoding="utf-8")
    assert any("report" in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_dependabot_must_be_configured(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    (tmp_path / DEPENDABOT_FILE).unlink()
    assert any(DEPENDABOT_FILE in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_the_foundation_role_gets_the_template_in_its_instructions() -> None:
    values = foundation_prompt_values()
    assert "<!-- baton-run: " in values["signals_workflow"]
    assert "BATON_FILL" in values["signals_workflow"]


def test_an_adopted_product_does_not_need_dependabot(tmp_path: Path) -> None:
    """取り込んだリポジトリは Dependabot の PR を扱わないので、土台役に設定を足させない（11.3 節、#131）。"""
    write_foundation(tmp_path)
    (tmp_path / DEPENDABOT_FILE).unlink()
    assert validate("project_adopted", tmp_path, PROJECT_FILE) == []


def test_an_adopted_product_still_needs_the_signals_workflow(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    (tmp_path / SIGNALS_WORKFLOW).unlink()
    assert any(SIGNALS_WORKFLOW in p for p in validate("project_adopted", tmp_path, PROJECT_FILE))
