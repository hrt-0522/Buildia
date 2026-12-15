"""型のひな形は、そのまま配達できる（M23 #251）：動かすための Dockerfile でイメージを作り、起こすと
生きているかを見る道が 200 を返す。"""

import os
import shutil
import subprocess
import time
import urllib.request
import uuid
from pathlib import Path

import pytest

from buildia.core.profiles import PROFILES_DIR, TEMPLATE_DIR, catalog, profile_dir
from tests.integration.conftest import docker_available

DEPLOYABLE = [p.ref for p in catalog() if p.deploy is not None]


@pytest.fixture(scope="module")
def docker() -> None:
    if not docker_available():
        if os.environ.get("BUILDIA_REQUIRE_DOCKER") == "1":
            pytest.fail("Docker が使えない（BUILDIA_REQUIRE_DOCKER=1）")
        pytest.skip("Docker が使えない")


def _docker(*args: str) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True, check=False)
    assert done.returncode == 0, f"docker {' '.join(args)}\n{done.stdout[-2000:]}\n{done.stderr[-3000:]}"
    return done.stdout.strip()


@pytest.mark.usefixtures("docker")
@pytest.mark.parametrize("ref", DEPLOYABLE)
def test_the_template_image_starts_and_is_healthy(ref: str, tmp_path: Path) -> None:
    profile = next(p for p in catalog() if p.ref == ref)
    assert profile.deploy is not None
    repo = tmp_path / "product"
    shutil.copytree(profile_dir(PROFILES_DIR, ref) / TEMPLATE_DIR, repo)
    tag = f"buildia-deploy-test:{uuid.uuid4().hex[:8]}"
    name = f"buildia-deploy-test-{uuid.uuid4().hex[:8]}"
    _docker("build", "-q", "-f", str(repo / profile.deploy.dockerfile), "-t", tag, str(repo))
    try:
        _docker("run", "-d", "--name", name, "-p", f"127.0.0.1::{profile.deploy.port}", tag)
        port = _docker("port", name, str(profile.deploy.port)).splitlines()[0].rsplit(":", 1)[1]
        user = _docker("exec", name, "id", "-u")
        assert user != "0"  # root で動かさない
        deadline, status = time.monotonic() + 60, 0
        while time.monotonic() < deadline and status != 200:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{profile.deploy.health}", timeout=2) as res:
                    status = res.status
            except OSError:
                time.sleep(1)
        assert status == 200, _docker("logs", name)
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)
        subprocess.run(["docker", "rmi", "-f", tag], capture_output=True, check=False)
