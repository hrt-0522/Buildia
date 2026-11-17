"""Mac のキーチェーンから秘密を取り出す。画面にもファイルにも出さない。"""

import getpass
import subprocess

CLAUDE_TOKEN_SERVICE = "baton-claude-oauth"  # noqa: S105 キーチェーンの項目の名前。秘密そのものではない
GITHUB_PAT_SERVICE = "baton-github-pat"


class SecretNotFoundError(RuntimeError):
    pass


def read_secret(service: str) -> str:
    done = subprocess.run(
        ["security", "find-generic-password", "-a", getpass.getuser(), "-s", service, "-w"],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0 or not done.stdout.strip():
        raise SecretNotFoundError(f"キーチェーンに {service} がない")
    return done.stdout.strip()
