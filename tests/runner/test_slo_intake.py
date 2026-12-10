"""SLO の予算を使い切りそうなときの入口（M14、#116）。

プロダクトの見張り（アラート）が repository_dispatch（slo-burn）を送ると、ひな形のワークフローが Issue を立てる。
Issue には SLO の名前の印が付く。ランナーは印で仕分ける：同じ SLO の知らせは数値が違っても 1 つの改善項目にまとめる。
"""

import os
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from application_creator.core.feature import PROJECT_FILE, SLO_WORKFLOW, slo_workflow
from application_creator.core.improvement import SIGNAL_LABEL, slo_of
from application_creator.core.validators import validate
from application_creator.roles import foundation_prompt_values, instructions
from tests.helpers import write_foundation
from tests.runner.test_improvement import setup

MARK = "<!-- application-creator-slo: {} -->"


def burn(slo: str, rate: float) -> str:
    return f"SLO {slo} の予算の減りが速い（burn rate {rate}）。\n\n{MARK.format(slo)}"


def test_the_slo_mark_is_read_from_the_issue() -> None:
    assert slo_of(burn("availability", 14.4)) == "availability"
    assert slo_of("ふつうの Issue") is None
    assert slo_of("<!-- application-creator-slo: ../../etc -->") is None


def test_an_slo_burn_becomes_an_improvement_item(tmp_path: Path) -> None:
    r, forge = setup(tmp_path)
    n = forge.open_signal("SLO の予算が減っている：availability", body=burn("availability", 14.4))
    r.take_signals()
    row = r.store.improvement(n)
    assert row is not None
    assert (row.verdict, row.kind, row.task_id) == ("new", "slo", "K001")


def test_the_same_slo_with_other_numbers_is_the_same_item(tmp_path: Path) -> None:
    r, forge = setup(tmp_path)
    first = forge.open_signal("SLO の予算が減っている：availability", body=burn("availability", 14.4))
    r.take_signals()
    second = forge.open_signal("SLO の予算が減っている：availability", body=burn("availability", 6.1))
    r.take_signals(force=True)
    row = r.store.improvement(second)
    assert row is not None
    assert (row.verdict, row.related) == ("duplicate", first)


def test_another_slo_is_another_item(tmp_path: Path) -> None:
    r, forge = setup(tmp_path)
    forge.open_signal("SLO の予算が減っている：availability", body=burn("availability", 14.4))
    r.take_signals()
    other = forge.open_signal("SLO の予算が減っている：latency", body=burn("latency", 3.0))
    r.take_signals(force=True)
    row = r.store.improvement(other)
    assert row is not None
    assert row.verdict == "new"


# ひな形のワークフロー


def workflow() -> Any:
    return yaml.safe_load(slo_workflow())


def test_the_workflow_listens_for_slo_burn_only() -> None:
    assert SLO_WORKFLOW == ".github/workflows/baton-slo.yml"
    on = workflow()[True]  # YAML の on は True として読まれる
    assert on["repository_dispatch"] == {"types": ["slo-burn"]}
    job = workflow()["jobs"]["slo"]
    assert job["permissions"] == {"issues": "write"}
    for step in job["steps"]:
        assert "${{" not in step.get("run", ""), "外から来た値は env で渡す（式の注入を防ぐ）"


def _script() -> str:
    steps = workflow()["jobs"]["slo"]["steps"]
    return str(next(s["run"] for s in steps if "run" in s))


@pytest.fixture
def fake_gh(tmp_path: Path) -> Path:
    """gh の作り物：呼ばれた引数を 1 行ずつ書く。開いている Issue の問い合わせには、何も無いと答える。"""
    log = tmp_path / "gh.log"
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> {log}\n', encoding="utf-8")
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    return log


def run_script(tmp_path: Path, slo: str, **extra: str) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
        "GH_TOKEN": "x",
        "REPO": "owner/app",
        "SLO": slo,
        "BURN_RATE": "14.4",
        "WINDOW": "1h",
        "BUDGET_LEFT": "0.31",
        "DETAIL": "",
        **extra,
    }
    return subprocess.run(["bash", "-c", _script()], env=env, capture_output=True, text=True, check=False)


def test_the_workflow_files_an_issue_with_the_mark(tmp_path: Path, fake_gh: Path) -> None:
    done = run_script(tmp_path, "availability")
    assert done.returncode == 0, done.stderr
    calls = fake_gh.read_text(encoding="utf-8")
    assert "api repos/owner/app/issues -f title=SLO の予算が減っている：availability" in calls
    assert f"labels[]={SIGNAL_LABEL}" in calls
    assert MARK.format("availability") in calls


@pytest.mark.parametrize("bad", ["", "../x", "a b", "x" * 65, "$(id)"])
def test_the_workflow_refuses_a_strange_slo_name(tmp_path: Path, fake_gh: Path, bad: str) -> None:
    done = run_script(tmp_path, bad)
    assert done.returncode != 0
    assert not fake_gh.exists()


def test_numbers_that_are_not_numbers_are_not_written(tmp_path: Path, fake_gh: Path) -> None:
    done = run_script(tmp_path, "availability", BURN_RATE="1; rm -rf /")
    assert done.returncode == 0, done.stderr
    assert "rm -rf" not in fake_gh.read_text(encoding="utf-8")


def test_the_payload_is_documented_for_the_alerting_side() -> None:
    text = slo_workflow()
    for key in ("client_payload.slo", "client_payload.burn_rate", "client_payload.window"):
        assert key in text


# 土台役が写すこと（プログラムが検査する）


def test_the_foundation_prompt_carries_the_slo_workflow() -> None:
    values = foundation_prompt_values()
    assert values["slo_workflow"] == slo_workflow()
    assert SLO_WORKFLOW in instructions("foundation", feature_id="F001", title="x", **values)


def test_a_new_product_needs_the_slo_workflow_as_is(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    assert validate("project", tmp_path, PROJECT_FILE) == []
    (tmp_path / SLO_WORKFLOW).unlink()
    assert any(SLO_WORKFLOW in p for p in validate("project", tmp_path, PROJECT_FILE))
    (tmp_path / SLO_WORKFLOW).write_text(slo_workflow().replace("slo-burn", "anything"), encoding="utf-8")
    assert any("ひな形と違う" in p for p in validate("project", tmp_path, PROJECT_FILE))


def test_an_adopted_repository_is_not_forced(tmp_path: Path) -> None:
    write_foundation(tmp_path)
    (tmp_path / SLO_WORKFLOW).unlink()
    assert not any(SLO_WORKFLOW in p for p in validate("project_adopted", tmp_path, PROJECT_FILE))
