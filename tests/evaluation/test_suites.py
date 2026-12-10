"""問題のセットの台帳（docs/evaluation.md の「問題のセット」）：一度使った版は書き換えない。"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from application_creator.evaluation.suites import (
    DEFAULT_EVALS,
    SuiteError,
    add_to_lock,
    check_lock,
    load_config,
    load_problems,
    read_lock,
)

ROOT = Path(__file__).resolve().parents[2]


def test_every_locked_version_is_unchanged() -> None:
    """台帳にある版の中身が変わったら、ここで落ちる。直すなら新しい版を作り、tools/lock_suite.py で足す。"""
    assert DEFAULT_EVALS == ROOT / "evals"
    assert check_lock(ROOT / "evals") == []
    assert "starter@v1" in read_lock(ROOT / "evals")


def test_the_first_suite_has_three_problems() -> None:
    problems = load_problems(ROOT / "evals", "starter@v1")
    kinds = sorted((p.problem.kind, p.problem.name) for p in problems)
    assert kinds == [("issue", "slugify-issue"), ("request", "kv-http-api"), ("request", "wordcount-cli")]
    for p in problems:
        assert p.prompt.strip()
        assert (p.folder / "fake" / "correct").is_dir()
        assert (p.folder / "fake" / "sloppy").is_dir()


def test_configs_are_read() -> None:
    assert load_config(ROOT / "evals", "baseline").diff.model_dump(exclude_defaults=True) == {}
    assert load_config(ROOT / "evals", "sloppy").fake == "sloppy"


def _copy(tmp_path: Path) -> Path:
    evals = tmp_path / "evals"
    shutil.copytree(ROOT / "evals", evals)
    return evals


def test_a_changed_locked_version_is_found(tmp_path: Path) -> None:
    evals = _copy(tmp_path)
    hidden = evals / "suites/starter/v1/slugify-issue/hidden/test_slugify_accept.py"
    hidden.write_text(hidden.read_text(encoding="utf-8") + "\n# 書き換え\n", encoding="utf-8")
    assert check_lock(evals) == ["starter@v1 の中身が変わった。一度使った版は書き換えない。直すなら新しい版を作る"]
    with pytest.raises(SuiteError, match="台帳と違う"):
        load_problems(evals, "starter@v1")
    with pytest.raises(SuiteError, match="新しい版を作る"):
        add_to_lock(evals, "starter@v1")


def test_a_new_version_is_added_with_the_tool(tmp_path: Path) -> None:
    evals = _copy(tmp_path)
    shutil.copytree(evals / "suites/starter/v1", evals / "suites/starter/v2")
    assert check_lock(evals) == ["starter@v2 が台帳に無い。tools/lock_suite.py starter@v2 で足す"]
    with pytest.raises(SuiteError, match="台帳に無い"):
        load_problems(evals, "starter@v2")
    done = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "lock_suite.py"), "starter@v2", "--evals", str(evals)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    lock = json.loads((evals / "suites.lock.json").read_text(encoding="utf-8"))["suites"]
    assert lock["starter@v2"] == lock["starter@v1"]  # 中身が同じなら同じハッシュ
    assert check_lock(evals) == []


def test_a_problem_without_hidden_tests_is_refused(tmp_path: Path) -> None:
    evals = _copy(tmp_path)
    shutil.copytree(evals / "suites/starter/v1", evals / "suites/starter/v2")
    shutil.rmtree(evals / "suites/starter/v2/wordcount-cli/hidden")
    with pytest.raises(SuiteError, match="受け入れテストが無い"):
        add_to_lock(evals, "starter@v2")
