"""型のひな形（#238）：写しただけで、型のコマンドと憲章の確かめ方がすべて通る（土台が CI で通る）。

ひな形を一時フォルダに写し、uv で依存を入れて動かす。uv が無い機械では飛ばす。
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from buildia.core.profiles import PROFILES_DIR, TEMPLATE_DIR, catalog, load_profile, profile_dir

PYTHON_PROFILES = [p.ref for p in catalog() if any(lang.startswith("Python") for lang in p.languages)]


def _run(command: str, cwd: Path) -> None:
    done = subprocess.run(command, shell=True, cwd=cwd, capture_output=True, text=True, check=False)  # noqa: S602
    assert done.returncode == 0, f"{command}\n{done.stdout[-3000:]}\n{done.stderr[-3000:]}"


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv が無い")
@pytest.mark.parametrize("ref", PYTHON_PROFILES)
def test_the_template_passes_its_own_checks(ref: str, tmp_path: Path) -> None:
    profile = load_profile(PROFILES_DIR, ref)
    repo = tmp_path / "product"
    shutil.copytree(profile_dir(PROFILES_DIR, ref) / TEMPLATE_DIR, repo)
    commands = profile.commands
    for command in (commands.setup, commands.test, commands.contract, commands.e2e, commands.bench):
        if command:
            _run(command, repo)
    for _, check in sorted(profile.charter.items()):
        if check.how == "command":
            _run(check.command, repo)
    _run(commands.format, repo)
