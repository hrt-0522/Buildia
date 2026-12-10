"""役のコンテナに観測の設定と Collector のネットワークを渡す（#113）。"""

import os
from pathlib import Path

import pytest

from application_creator.adapters.containers import ContainerOutcome, ContainerSpec
from application_creator.agent.__main__ import run as agent_run
from application_creator.core.models import FakeAction, RoleSpec, RunSpec
from application_creator.runner.single_run import run_once
from tests.helpers import make_repo

ROLE = RoleSpec(name="実装役", writable=["src/*"])
OTEL = {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://collector:4318"}


class Spy:
    def __init__(self) -> None:
        self.specs: list[ContainerSpec] = []

    def run(self, spec: ContainerSpec, timeout_s: float) -> ContainerOutcome:
        self.specs.append(spec)
        return ContainerOutcome(exit_code=1, logs="", timed_out=False)


def launch(tmp_path: Path, fake: list[FakeAction] | None) -> ContainerSpec:
    spy = Spy()
    spec = RunSpec(run_id="r1", task_id="T1", role=ROLE, prompt="p", fake_script=fake)
    repo = make_repo(tmp_path / "repo")
    run_once(spec, repo, tmp_path / "runs" / "r1", image="img", containers=spy, telemetry_env=OTEL, egress_network="n")
    return spy.specs[0]


def test_a_real_role_gets_the_telemetry_settings_and_the_inside_network(tmp_path: Path) -> None:
    spec = launch(tmp_path, None)
    assert spec.env["OTEL_EXPORTER_OTLP_ENDPOINT"] == "http://collector:4318"
    assert spec.network_name == "n"


def test_a_fake_role_has_no_network_so_no_telemetry(tmp_path: Path) -> None:
    spec = launch(tmp_path, [])
    assert "OTEL_EXPORTER_OTLP_ENDPOINT" not in spec.env
    assert spec.network is False


def test_the_agent_stamps_claude_codes_records_with_the_task(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OTEL_RESOURCE_ATTRIBUTES", raising=False)
    spec = RunSpec(run_id="r1", task_id="F001-T001", role=ROLE, prompt="", fake_script=[], node="impl", attempt=2)
    out = tmp_path / "out"
    out.mkdir()
    agent_run(spec, tmp_path, out)
    attrs = dict(pair.split("=", 1) for pair in os.environ["OTEL_RESOURCE_ATTRIBUTES"].split(","))
    assert attrs["app_creator.task.id"] == "F001-T001"
    assert attrs["app_creator.attempt"] == "2"
    assert attrs["app_creator.node"] == "impl"
