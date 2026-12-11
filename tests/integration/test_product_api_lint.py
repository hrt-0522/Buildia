"""プロダクトの HTTP の API の書き方（Spectral）と壊す変更（oasdiff）を、ひな形の api の job の run で本物の
イメージを使って確かめる（#156）。Docker が要る。イメージはダイジェストで固定してある。
"""

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from application_creator.core.feature import contracts_template
from tests.integration.conftest import docker_available

IDENT = ["-c", "user.name=t", "-c", "user.email=t@example.com"]


@pytest.fixture(autouse=True)
def need_docker() -> None:
    if not docker_available():
        if os.environ.get("APPLICATION_CREATOR_REQUIRE_DOCKER") == "1":
            pytest.fail("Docker が使えない（APPLICATION_CREATOR_REQUIRE_DOCKER=1）")
        pytest.skip("Docker が使えない")


def api(paths: dict[str, Any]) -> str:
    problem = {"application/problem+json": {"schema": {"type": "object"}}}
    doc = {
        "openapi": "3.1.0",
        "info": {"title": "試し", "version": "1.0.0", "description": "試し", "contact": {"name": "t"}},
        "servers": [{"url": "http://localhost"}],
        "tags": [{"name": "items", "description": "品物"}],
        "paths": {
            path: {
                "get": {
                    "operationId": op,
                    "summary": op,
                    "description": op,
                    "tags": ["items"],
                    "parameters": [
                        {"name": name.strip("{}"), "in": "path", "required": True, "schema": {"type": "string"}}
                        for name in path.split("/")
                        if name.startswith("{")
                    ],
                    "responses": {
                        "200": {
                            "description": "ok",
                            "content": {"application/json": {"schema": {"type": "object"}}},
                        },
                        "404": {"description": "無い", "content": problem},
                    },
                }
            }
            for path, op in paths.items()
        },
    }
    return json.dumps(doc, ensure_ascii=False)


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *IDENT, *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def run(root: Path, tmp_path: Path, base: str) -> subprocess.CompletedProcess[str]:
    steps = yaml.safe_load(contracts_template())["jobs"]["api"]["steps"]
    temp = tmp_path / "runner-temp"
    temp.mkdir(exist_ok=True)
    env = os.environ | {"RUNNER_TEMP": str(temp), "EVENT": "pull_request", "BASE_SHA": base}
    return subprocess.run(
        ["bash", "-c", steps[-1]["run"]], cwd=root, env=env, capture_output=True, text=True, check=False, timeout=600
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "api").mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    (root / "api" / "openapi.json").write_text(api({"/items": "list_items", "/items/{id}": "get_item"}))
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    return root


def test_a_compatible_change_passes(repo: Path, tmp_path: Path) -> None:
    base = git(repo, "rev-parse", "HEAD")
    paths = {"/items": "list_items", "/items/{id}": "get_item", "/tags": "list_tags"}
    (repo / "api" / "openapi.json").write_text(api(paths))
    git(repo, "commit", "-qam", "add")
    done = run(repo, tmp_path, base)
    assert done.returncode == 0, done.stdout + done.stderr


def test_removing_an_operation_is_a_breaking_change(repo: Path, tmp_path: Path) -> None:
    base = git(repo, "rev-parse", "HEAD")
    (repo / "api" / "openapi.json").write_text(api({"/items": "list_items"}))
    git(repo, "commit", "-qam", "remove")
    done = run(repo, tmp_path, base)
    assert done.returncode != 0
    assert "api-path-removed" in done.stdout + done.stderr or "removed" in done.stdout + done.stderr


def test_a_broken_document_fails_the_lint(repo: Path, tmp_path: Path) -> None:
    base = git(repo, "rev-parse", "HEAD")
    (repo / "api" / "openapi.json").write_text(json.dumps({"openapi": "3.1.0", "paths": {"/x": {"get": {}}}}))
    git(repo, "commit", "-qam", "broken")
    done = run(repo, tmp_path, base)
    assert done.returncode != 0
