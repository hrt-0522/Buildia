"""#16：土台のイメージに AWS Emulator を入れ、AWS を使うタスクのコンテナでだけ起動する。"""

import subprocess
from pathlib import Path

import pytest

from application_creator.adapters.images import build_agent_image, build_product_image
from application_creator.core.models import FakeAction, RoleSpec, RunSpec
from application_creator.runner.single_run import run_check, run_once
from tests.integration.conftest import docker_available

ROLE = RoleSpec(name="実装役（作り物）", writable=["src/*"])
S3 = (
    "python -c \"import boto3; s3 = boto3.client('s3'); s3.create_bucket(Bucket='application-creator'); "
    "print([b['Name'] for b in s3.list_buckets()['Buckets']])\""
)


@pytest.fixture(scope="module")
def aws_image(tmp_path_factory: pytest.TempPathFactory) -> str:
    if not docker_available():
        pytest.skip("Docker が使えない")
    build_agent_image("application-creator-agent:test-aws", install_sdk=False, install_emulator=True)
    product = tmp_path_factory.mktemp("product")
    (product / ".baton").mkdir()
    (product / ".baton" / "Dockerfile").write_text(
        # extra_ca は、TLS を検査するプロキシの内側でビルドするときだけ（APPLICATION_CREATOR_EXTRA_CA_CERT）
        "ARG BASE\nFROM ${BASE}\nUSER root\n"
        "RUN --mount=type=secret,id=extra_ca "
        "if [ -s /run/secrets/extra_ca ]; then export PIP_CERT=/run/secrets/extra_ca; fi; "
        "pip install --no-cache-dir boto3\nUSER agent\n",
        encoding="utf-8",
    )
    return build_product_image(product, base="application-creator-agent:test-aws")


def spec(command: str, aws: bool) -> RunSpec:
    return RunSpec(
        run_id=f"A-aws-{aws}",
        task_id="T",
        role=ROLE,
        prompt="",
        aws=aws,
        fake_script=[FakeAction(kind="bash", command=command)],
    )


def test_s3_works_against_the_emulator_in_an_aws_task(aws_image: str, worktree: Path, tmp_path: Path) -> None:
    record = run_once(spec(S3, aws=True), worktree, tmp_path / "run", image=aws_image)
    assert record.outcomes[0].ok, record.outcomes[0].error
    assert record.outcomes[0].output.strip() == "['application-creator']"


def test_the_emulator_is_not_started_for_other_tasks(aws_image: str, worktree: Path, tmp_path: Path) -> None:
    record = run_once(
        spec("pgrep -x aws-emulator || echo 無い; env | cut -d= -f1", aws=False),
        worktree,
        tmp_path / "run",
        image=aws_image,
    )
    output = record.outcomes[0].output
    assert "無い" in output
    assert not [n for n in output.split() if n.startswith("AWS_")]


def test_test_gate_can_use_the_emulator_too(aws_image: str, worktree: Path, tmp_path: Path) -> None:
    code, log = run_check("A-gate-aws", S3, worktree, tmp_path / "gate", image=aws_image, aws=True)
    assert code == 0, log
    assert "['application-creator']" in log


def test_emulator_package_matches_the_cpu() -> None:
    if not docker_available():
        pytest.skip("Docker が使えない")
    out = subprocess.run(
        ["docker", "run", "--rm", "--entrypoint", "aws-emulator", "application-creator-agent:test-aws", "-v"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert out.returncode == 0, out.stderr
