"""本物の役のコンテナは、通信を絞るプロキシの内側のネットワークにだけ入る（#145）。"""

from pathlib import Path

import pytest

from application_creator.adapters import egress as proxy
from application_creator.adapters.containers import ContainerOutcome, ContainerSpec
from application_creator.core import egress
from application_creator.core.models import FakeAction, RoleSpec, RunSpec
from application_creator.roles import researcher
from application_creator.runner import __main__ as entry
from application_creator.runner import executors
from application_creator.runner.single_run import run_once
from tests.helpers import make_repo

IMPLEMENTER = RoleSpec(name="実装役", writable=["src/*"], tools=["Read", "Write", "Bash"])


class Spy:
    def __init__(self) -> None:
        self.specs: list[ContainerSpec] = []

    def run(self, spec: ContainerSpec, timeout_s: float) -> ContainerOutcome:
        self.specs.append(spec)
        return ContainerOutcome(exit_code=1, logs="", timed_out=False)


def launch(
    tmp_path: Path, role: RoleSpec, fake: list[FakeAction] | None, egress_network: str | None = "agents"
) -> ContainerSpec:
    spy = Spy()
    spec = RunSpec(run_id="r1", task_id="T1", role=role, prompt="p", fake_script=fake)
    repo = make_repo(tmp_path / "repo")
    run_once(spec, repo, tmp_path / "runs" / "r1", image="img", containers=spy, egress_network=egress_network)
    return spy.specs[0]


def test_a_real_role_joins_the_inside_network_and_uses_the_strict_proxy(tmp_path: Path) -> None:
    spec = launch(tmp_path, IMPLEMENTER, None)
    assert spec.network is True
    assert spec.network_name == "agents"
    assert spec.env["HTTPS_PROXY"] == f"http://egress:{egress.STRICT_PORT}"
    assert spec.env["HTTP_PROXY"] == f"http://egress:{egress.STRICT_PORT}"
    assert "collector" in spec.env["NO_PROXY"].split(",")
    assert spec.env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] == "1"


def test_the_researcher_uses_the_web_port(tmp_path: Path) -> None:
    spec = launch(tmp_path, researcher(), None)
    assert spec.env["HTTPS_PROXY"] == f"http://egress:{egress.WEB_PORT}"


def test_a_fake_role_has_no_network_and_no_proxy(tmp_path: Path) -> None:
    spec = launch(tmp_path, IMPLEMENTER, [])
    assert spec.network is False
    assert spec.network_name is None
    assert "HTTPS_PROXY" not in spec.env


def test_a_real_role_does_not_start_without_the_proxy(tmp_path: Path) -> None:
    spy = Spy()
    spec = RunSpec(run_id="r1", task_id="T1", role=IMPLEMENTER, prompt="p")
    with pytest.raises(RuntimeError, match="通信を絞る"):
        run_once(spec, make_repo(tmp_path / "repo"), tmp_path / "runs" / "r1", image="img", containers=spy)
    assert spy.specs == []


def test_the_runner_starts_the_proxy_with_the_extra_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, tuple[str, ...]]] = []

    def fake_ensure(image: str, *, extra_hosts: tuple[str, ...] = ()) -> str:
        calls.append((image, extra_hosts))
        return "agents"

    monkeypatch.setattr(proxy, "ensure", fake_ensure)
    monkeypatch.setenv(egress.ALLOW_ENV, "github.com")
    assert entry.start_egress("img") == "agents"
    assert calls == [("img", ("github.com",))]


def test_the_docker_executor_hands_the_inside_network_to_each_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    def fake_run_once(*args: object, **kwargs: object) -> None:
        seen.update(kwargs)

    monkeypatch.setattr(executors, "run_once", fake_run_once)
    spec = RunSpec(run_id="r1", task_id="T1", role=IMPLEMENTER, prompt="p")
    executors.DockerExecutor("img", egress_network="agents")(spec, tmp_path, tmp_path / "run")
    assert seen["egress_network"] == "agents"
