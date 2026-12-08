"""キーチェーンの項目の名前は、Baton から Application Creator に変えた。Mac に入れてある古い名前の項目も読めること。"""

import subprocess
from typing import Any

import pytest

from application_creator.adapters import keychain


def fake_security(present: dict[str, str]) -> Any:
    def run(args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        service = args[args.index("-s") + 1]
        if service in present:
            return subprocess.CompletedProcess(args, 0, stdout=present[service] + "\n", stderr="")
        return subprocess.CompletedProcess(args, 44, stdout="", stderr="not found")

    return run


def test_new_name_is_read_first(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        subprocess, "run", fake_security({"application-creator-github-pat": "new", "baton-github-pat": "old"})
    )
    assert keychain.read_secret(keychain.GITHUB_PAT_SERVICE) == "new"


def test_old_name_is_read_when_the_new_one_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(subprocess, "run", fake_security({"baton-claude-oauth": "old"}))
    assert keychain.read_secret(keychain.CLAUDE_TOKEN_SERVICE) == "old"


def test_missing_both_names_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(subprocess, "run", fake_security({}))
    with pytest.raises(keychain.SecretNotFoundError, match="application-creator-github-pat"):
        keychain.read_secret(keychain.GITHUB_PAT_SERVICE)
