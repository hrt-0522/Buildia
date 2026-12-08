"""コンテナに渡す環境変数。

渡すものを決め打ちにする（許可した名前だけ）。Mac の環境変数をそのまま渡さないので、本物の AWS の認証情報や
GitHub のトークンは入らない（要件 10 節、基本設計書 9.2・9.4 節）。forbidden_keys は、それを最後に確かめる。
"""

from collections.abc import Mapping

FORBIDDEN_PREFIXES = ("AWS_", "GH_", "GITHUB_")

AGENT_HOME = "/home/agent"


def container_env(run_id: str, claude_token: str | None) -> dict[str, str]:
    env = {"APPLICATION_CREATOR_RUN_ID": run_id, "HOME": AGENT_HOME}
    if claude_token:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = claude_token
    return env


def forbidden_keys(env: Mapping[str, str]) -> list[str]:
    return sorted(k for k in env if k.startswith(FORBIDDEN_PREFIXES))
