"""Mac のキーチェーンから秘密を取り出す。画面にもファイルにも出さない。"""

import getpass
import subprocess

CLAUDE_TOKEN_SERVICE = "buildia-claude-oauth"  # noqa: S105 キーチェーンの項目の名前。秘密そのものではない
GITHUB_PAT_SERVICE = "buildia-github-pat"
CLOUD_ROUTINE_SERVICE = "buildia-cloud-routine"
# 名前を変える前（Application Creator・Baton のころ）の項目。
# Mac に入れ直さなくても動くよう、新しい名前が無ければこちらを読む
OLD_SERVICES = {
    CLAUDE_TOKEN_SERVICE: ("application-creator-claude-oauth", "baton-claude-oauth"),
    GITHUB_PAT_SERVICE: ("application-creator-github-pat", "baton-github-pat"),
    CLOUD_ROUTINE_SERVICE: ("application-creator-cloud-routine",),
}


class SecretNotFoundError(RuntimeError):
    pass


def read_secret(service: str) -> str:
    try:
        return _read(service)
    except SecretNotFoundError:
        for old in OLD_SERVICES.get(service, ()):
            try:
                return _read(old)
            except SecretNotFoundError:
                continue
        raise SecretNotFoundError(f"キーチェーンに {service} がない") from None


def _read(service: str) -> str:
    done = subprocess.run(
        ["security", "find-generic-password", "-a", getpass.getuser(), "-s", service, "-w"],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0 or not done.stdout.strip():
        raise SecretNotFoundError(f"キーチェーンに {service} がない")
    return done.stdout.strip()
