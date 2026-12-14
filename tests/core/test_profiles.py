"""型（プロファイル、#238）：形・台帳・憲章の確かめ方の抜け。"""

import json
import shutil
from pathlib import Path

import pytest

from buildia.core.charter import RULE_IDS
from buildia.core.feature import ProjectInfo
from buildia.core.profiles import (
    PROFILES_DIR,
    ProfileError,
    add_to_lock,
    catalog,
    check_lock,
    check_profile,
    egress_hosts,
    load_profile,
    parse_profile_ref,
    profile_dir,
)


def test_the_catalog_has_python_service() -> None:
    names = [p.name for p in catalog()]
    assert "python-service" in names


@pytest.mark.parametrize("ref", [f"{p.name}@v{p.version}" for p in catalog()])
def test_each_profile_is_well_formed(ref: str) -> None:
    assert check_profile(profile_dir(PROFILES_DIR, ref)) == []


@pytest.mark.parametrize("ref", [f"{p.name}@v{p.version}" for p in catalog()])
def test_each_profile_covers_every_charter_rule(ref: str) -> None:
    profile = load_profile(PROFILES_DIR, ref)
    assert sorted(profile.charter) == sorted(RULE_IDS)


def test_the_ledger_matches() -> None:
    assert check_lock(PROFILES_DIR) == []


def _copy(tmp_path: Path) -> Path:
    root = tmp_path / "profiles"
    shutil.copytree(PROFILES_DIR, root, ignore=shutil.ignore_patterns("__pycache__"))
    return root


def test_a_changed_version_is_caught(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    (profile_dir(root, "python-service@v1") / "rules.md").write_text("変えた\n", encoding="utf-8")
    assert any("python-service@v1" in p for p in check_lock(root))


def test_a_version_missing_from_the_ledger_is_caught(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    shutil.copytree(profile_dir(root, "python-service@v2"), root / "python-service" / "v99")
    data = json.loads((root / "python-service" / "v99" / "profile.json").read_text(encoding="utf-8"))
    data["version"] = 99
    (root / "python-service" / "v99" / "profile.json").write_text(json.dumps(data), encoding="utf-8")
    assert any("python-service@v99" in p for p in check_lock(root))
    add_to_lock(root, "python-service@v99")
    assert check_lock(root) == []
    (root / "python-service" / "v99" / "rules.md").write_text("変えた\n", encoding="utf-8")
    with pytest.raises(ProfileError, match="中身が違う"):  # 一度足した版は、中身を変えたら足し直せない
        add_to_lock(root, "python-service@v99")


def test_a_missing_charter_rule_is_caught(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    path = profile_dir(root, "python-service@v1") / "profile.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["charter"]["C2"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert any("C2" in p for p in check_profile(path.parent))


def test_not_applicable_is_only_for_rules_the_profile_cannot_have(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    path = profile_dir(root, "python-service@v1") / "profile.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["charter"]["C9"] = {"how": "not_applicable", "reason": "面倒"}
    path.write_text(json.dumps(data), encoding="utf-8")
    assert any("C9" in p for p in check_profile(path.parent))


def test_a_command_rule_needs_a_command(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    path = profile_dir(root, "python-service@v1") / "profile.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["charter"]["C2"] = {"how": "command", "command": ""}
    path.write_text(json.dumps(data), encoding="utf-8")
    assert any("C2" in p for p in check_profile(path.parent))


def test_profile_refs() -> None:
    assert parse_profile_ref("python-service@v1") == ("python-service", 1)
    with pytest.raises(ProfileError):
        parse_profile_ref("python-service")


def test_project_info_names_its_profile() -> None:
    assert ProjectInfo(test_command="true", profile="python-service@v1").profile == "python-service@v1"
    with pytest.raises(ValueError, match="pattern"):
        ProjectInfo(test_command="true", profile="python service")


def test_egress_hosts_gather_every_profiles_hosts(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    path = profile_dir(root, "python-service@v1") / "profile.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["egress"] = ["Static.Rust-Lang.org", "crates.io"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert egress_hosts(root) == ("crates.io", "static.rust-lang.org")


def test_profile_egress_hosts_must_be_public_names(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    path = profile_dir(root, "python-service@v1") / "profile.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["egress"] = ["localhost"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert any("egress" in p for p in check_profile(path.parent))


def test_the_template_ci_runs_on_every_push() -> None:
    """ぶつかった PR では pull_request のワークフローが動かない（#244）。どのブランチの push でも動くこと。"""
    problems = check_profile(profile_dir(PROFILES_DIR, "python-service@v1"))
    assert any("push" in p for p in problems)
    assert catalog()[0].ref != "python-service@v1"
