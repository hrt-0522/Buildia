"""コンテナに渡す環境変数（要件 10 節、基本設計書 9.2・9.4 節）。"""

import pytest

from application_creator.core.env import FORBIDDEN_PREFIXES, container_env, forbidden_keys


def test_only_listed_keys_are_passed() -> None:
    env = container_env(run_id="A-1", claude_token=None)
    assert set(env) == {"APPLICATION_CREATOR_RUN_ID", "HOME"}


def test_claude_token_is_passed_only_when_given() -> None:
    env = container_env(run_id="A-1", claude_token="tok")
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "tok"


@pytest.mark.parametrize(
    "key",
    ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_PROFILE", "GH_TOKEN", "GITHUB_TOKEN"],
)
def test_forbidden_keys_are_detected(key: str) -> None:
    assert forbidden_keys({key: "x", "HOME": "/home/agent"}) == [key]


def test_forbidden_prefixes_cover_aws_and_github() -> None:
    assert "AWS_" in FORBIDDEN_PREFIXES
    assert "GH_" in FORBIDDEN_PREFIXES
    assert "GITHUB_" in FORBIDDEN_PREFIXES
