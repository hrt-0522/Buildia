"""型を機能のグラフにつなぐ（#239）：基本設計役が型を選び、ランナーが型を置き、土台役が型のとおりに埋める。"""

import json
import subprocess
from pathlib import Path

from buildia.adapters.state import StateStore
from buildia.core.charter import CHARTER_FILE, render_charter
from buildia.core.feature import PROJECT_FILE
from buildia.core.models import FakeAction
from buildia.core.plan import Plan
from buildia.core.profiles import PROFILES_DIR, catalog, load_profile, materialize, profile_dir
from buildia.core.validators import validate
from buildia.roles import feature_flow
from buildia.runner.loop import Runner
from tests.helpers import FakeForge, InlineChecker, foundation_files, make_origin
from tests.runner.test_feature_flow import FEATURE_SCRIPTS, REQUEST, TEST_COMMAND, build, out, w, with_fakes

REF = next(p.ref for p in catalog() if p.name == "python-service")  # 最新の版
CHOICE = "docs/baton/F001/profile.json"


def project_from_profile(ref: str = REF) -> dict[str, object]:
    c = load_profile(PROFILES_DIR, ref).commands
    return {
        "profile": ref,
        "setup_command": c.setup,
        "test_command": c.test,
        "format_command": c.format,
        "e2e_command": c.e2e,
        "bench_command": c.bench,
        "contract_command": c.contract,
    }


def test_a_new_product_chooses_a_profile_after_the_design_review() -> None:
    flow = feature_flow("F001", "まとめて出す", REQUEST, profiles=True)
    names = [n.name for n in flow.nodes]
    assert names.index("design-review") < names.index("profile-check") < names.index("foundation")
    check = flow.nodes[names.index("profile-check")]
    assert (check.kind, check.check, check.path, check.back_to) == ("validate", "profile_choice", CHOICE, "design")
    design = flow.nodes[names.index("design")]
    assert REF in design.prompt
    assert CHOICE in design.role.writable  # type: ignore[union-attr]


def test_adopted_repos_and_old_flows_have_no_profile_step() -> None:
    assert "profile-check" not in [n.name for n in feature_flow("F001", "t", "r", adopted=True, profiles=True).nodes]
    assert "profile-check" not in [n.name for n in feature_flow("F001", "t", "r").nodes]


def test_the_choice_must_name_a_profile_in_the_catalog(tmp_path: Path) -> None:
    (tmp_path / "docs/baton/F001").mkdir(parents=True)
    path = tmp_path / CHOICE
    path.write_text(json.dumps({"profile": "", "reason": "ゲームの型が無い"}), encoding="utf-8")
    assert any("合う型が無い" in p for p in validate("profile_choice", tmp_path, CHOICE))
    path.write_text(json.dumps({"profile": "cobol-batch@v1", "reason": "x"}), encoding="utf-8")
    assert any("cobol-batch@v1" in p for p in validate("profile_choice", tmp_path, CHOICE))
    path.write_text(json.dumps({"profile": REF, "reason": "API"}), encoding="utf-8")
    assert validate("profile_choice", tmp_path, CHOICE) == []


def test_materialize_puts_the_profile_in_place_without_overwriting(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# もとからある\n", encoding="utf-8")
    written = materialize(PROFILES_DIR, REF, tmp_path)
    assert (tmp_path / CHARTER_FILE).read_text(encoding="utf-8") == render_charter()
    folder = profile_dir(PROFILES_DIR, REF)
    assert (tmp_path / ".baton/Dockerfile").read_bytes() == (folder / "Dockerfile").read_bytes()
    assert (tmp_path / ".baton/profile/rules.md").read_bytes() == (folder / "rules.md").read_bytes()
    assert (tmp_path / "src/app/api/__init__.py").is_file()
    assert (tmp_path / "README.md").read_text(encoding="utf-8") == "# もとからある\n"
    assert "README.md" not in written


def _foundation_check(tmp_path: Path, project: dict[str, object]) -> list[str]:
    materialize(PROFILES_DIR, REF, tmp_path)
    files = foundation_files("uv run pytest -q")
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    (tmp_path / PROJECT_FILE).write_text(json.dumps(project), encoding="utf-8")
    return validate("project", tmp_path, PROJECT_FILE)


def test_the_foundation_must_follow_the_profile(tmp_path: Path) -> None:
    assert _foundation_check(tmp_path / "ok", project_from_profile()) == []
    wrong = {**project_from_profile(), "test_command": "pytest", "profile": ""}
    problems = _foundation_check(tmp_path / "ng", wrong)
    assert any("test_command" in p for p in problems)
    assert any("profile" in p for p in problems)
    (tmp_path / "ng" / ".baton/Dockerfile").write_text("FROM x\n", encoding="utf-8")
    assert any(".baton/Dockerfile" in p for p in validate("project", tmp_path / "ng", PROJECT_FILE))


def test_a_request_with_a_profile_goes_to_main(tmp_path: Path) -> None:
    origin, repo = make_origin(tmp_path, {"README.md": "# 試し\n"})
    forge = FakeForge(origin, TEST_COMMAND)
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    files = foundation_files(TEST_COMMAND)
    files[PROJECT_FILE] = json.dumps(project_from_profile())
    scripts: dict[str, list[FakeAction]] = {
        **FEATURE_SCRIPTS,
        "design": [*FEATURE_SCRIPTS["design"], w(CHOICE, json.dumps({"profile": REF, "reason": "API"}))],
        "foundation": [
            w("tests/run.sh", 'for f in tests/t_*.sh; do [ -e "$f" ] || continue; sh "$f" || exit 1; done\n'),
            *(w(rel, text) for rel, text in files.items()),
        ],
        "plan": [out({"order": ["T1", "T2", "T9"], "stacks": [], "reason": "順に"})],
    }
    flow = with_fakes(feature_flow("F001", "まとめて出す", REQUEST, profiles=True), scripts)
    store.load_plan(Plan(plan_id="F001", tasks=[flow]))
    Runner(
        store=store, repo=repo, home=home, executor=InlineChecker(), forge=forge, poll_s=0.01, build_tasks=build
    ).run()

    assert {t.task_id: t.status for t in store.tasks()}["F001"] == "done"

    def show(path: str) -> str:
        done = subprocess.run(["git", "show", f"main:{path}"], cwd=origin, capture_output=True, text=True, check=False)
        return done.stdout

    assert show(CHARTER_FILE) == render_charter()
    assert show(".baton/profile/profile.json")
    assert show("src/app/api/__init__.py")
    assert json.loads(show(PROJECT_FILE))["profile"] == REF
