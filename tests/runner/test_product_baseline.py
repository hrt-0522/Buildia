"""M14（#116）の完了の条件を、作り物の役と作り物の GitHub で通す：新しいプロダクトの土台が OTLP で記録を出し、
約束のテスト（contract_command）と文書の鮮度の検査が CI で通る。

作り物の土台役は、小さな Python のひな形（tests/fixtures/product_sample）と、検査に通る土台（ひな形の
ワークフローと Collector の設定）を置く。作り物の CI は、ひな形のワークフロー（baton-contracts）の run を
そのまま動かす。本物の Collector に届くことは tests/integration/test_product_collector.py、本物の役の出来は Mac で。
"""

import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
import yaml
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

from application_creator.adapters.state import StateStore
from application_creator.core.feature import PROJECT_FILE, contracts_template
from application_creator.core.plan import Plan
from application_creator.roles import feature_flow
from application_creator.runner.loop import Runner
from tests.helpers import FakeForge, InlineChecker, foundation_files, make_origin
from tests.runner.test_feature_flow import FEATURE_SCRIPTS, REQUEST, TEST_COMMAND, build, w, with_fakes

SAMPLE = Path(__file__).resolve().parent.parent / "fixtures" / "product_sample"
CACHES = {"__pycache__", ".mypy_cache", ".pytest_cache"}
CONTRACT_COMMAND = f"{shlex.quote(sys.executable)} -m pytest -q -p no:cacheprovider"


def sample_files() -> dict[str, str]:
    return {
        p.relative_to(SAMPLE).as_posix(): p.read_text(encoding="utf-8")
        for p in sorted(SAMPLE.rglob("*"))
        if p.is_file() and not CACHES & set(p.relative_to(SAMPLE).parts)
    }


def runs(job: str) -> str:
    """ひな形の job の最後の step の run（CI が動かすもの）。"""
    jobs: dict[str, Any] = yaml.safe_load(contracts_template())["jobs"]
    script: str = jobs[job]["steps"][-1]["run"]
    return script


def ci_command(scripts: Path) -> str:
    """作り物の CI：テストと、ひな形の contracts と freshness の job の run。PR の本文は FakeForge が渡す。"""
    (scripts / "contracts.sh").write_text(runs("contracts"), encoding="utf-8")
    (scripts / "freshness.sh").write_text(runs("freshness"), encoding="utf-8")
    return (
        f"{TEST_COMMAND} && bash {scripts}/contracts.sh && "
        f'BASE_SHA="$(git merge-base origin/main HEAD)" HEAD_REF=x bash {scripts}/freshness.sh'
    )


def test_a_product_made_by_fake_roles_passes_its_contracts_and_freshness_in_ci(tmp_path: Path) -> None:
    origin, repo = make_origin(tmp_path, {"README.md": "# 試し\n"})
    scripts = tmp_path / "ci"
    scripts.mkdir()
    forge = FakeForge(origin, ci_command(scripts))
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    foundation = [
        *FEATURE_SCRIPTS["foundation"],
        *(w(rel, text) for rel, text in sample_files().items()),
        w(PROJECT_FILE, foundation_files(TEST_COMMAND, CONTRACT_COMMAND)[PROJECT_FILE]),
    ]
    flow = with_fakes(feature_flow("F001", "まとめて出す", REQUEST), {**FEATURE_SCRIPTS, "foundation": foundation})
    store.load_plan(Plan(plan_id="F001", tasks=[flow]))
    Runner(
        store=store, repo=repo, home=home, executor=InlineChecker(), forge=forge, poll_s=0.01, build_tasks=build
    ).run()

    states = {t.task_id: (t.status, store.progress(t.task_id).reason) for t in store.tasks()}
    assert states == {k: ("done", "") for k in ("F001", "F001-T1", "F001-T2", "F001-T9")}
    assert all(p["merged"] for p in forge.prs.values())
    project = json.loads(
        subprocess.run(
            ["git", "show", f"main:{PROJECT_FILE}"], cwd=origin, capture_output=True, text=True, check=True
        ).stdout
    )
    assert project["contract_command"] == CONTRACT_COMMAND
    # タスクの PR は、コードだけを変えたので、実装役の理由を本文に持つ。機能の PR はひな形の docs/design.md も
    # 置いたので、理由は要らない（ランナーは入れない。#158）
    for pr in forge.prs.values():
        assert ("\n文書の変更なし：" in pr["body"]) is (pr["branch"] != "docs/F001"), pr["branch"]


def test_the_fake_ci_catches_a_code_change_without_docs(tmp_path: Path) -> None:
    """作り物の CI が鮮度の検査を本当に動かしていること（落ちる側）。"""
    origin, _ = make_origin(
        tmp_path, {**sample_files(), **foundation_files(TEST_COMMAND, CONTRACT_COMMAND), "tests/run.sh": "true\n"}
    )
    scripts = tmp_path / "ci"
    scripts.mkdir()
    work = tmp_path / "work"
    subprocess.run(["git", "clone", "-q", str(origin), str(work)], check=True)
    (work / "src" / "sample_product" / "jobs.py").write_text(
        (work / "src" / "sample_product" / "jobs.py").read_text(encoding="utf-8") + "\n# 直した\n", encoding="utf-8"
    )
    ident = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", *ident, "commit", "-qam", "code only"], cwd=work, check=True)
    env = os.environ | {"PYTHONDONTWRITEBYTECODE": "1", "PR_BODY": ""}
    done = subprocess.run(
        ["bash", "-c", ci_command(scripts)], cwd=work, capture_output=True, text=True, env=env, check=False
    )
    assert done.returncode == 1
    assert "src/sample_product/jobs.py" in done.stdout


def test_the_sample_is_typed(tmp_path: Path) -> None:
    """ひな形は別のプロダクトなので、Application Creator の mypy から外し、写した先で同じ厳しさで検査する。"""
    copy = tmp_path / "sample"
    shutil.copytree(SAMPLE, copy, ignore=shutil.ignore_patterns(*CACHES))
    done = subprocess.run(
        [sys.executable, "-m", "mypy", "--strict", "--no-incremental", "src", "contract_tests"],
        cwd=copy,
        env=os.environ | {"MYPYPATH": "src"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr


# OTLP で記録を出す


class Receiver(BaseHTTPRequestHandler):
    bodies: list[tuple[str, bytes]]

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        self.bodies.append((self.path, self.rfile.read(length)))
        self.send_response(200)
        self.send_header("Content-Type", "application/x-protobuf")
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        pass


@pytest.fixture
def receiver() -> Iterator[tuple[str, list[tuple[str, bytes]]]]:
    """OTLP/HTTP の受け口の作り物（127.0.0.1 の空いた番号）。届いた中身を覚える。"""
    bodies: list[tuple[str, bytes]] = []
    handler = type("Handler", (Receiver,), {"bodies": bodies})
    server = HTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}", bodies
    server.shutdown()
    server.server_close()


def run_sample(endpoint: str | None) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("OTEL_")}
    env |= {"PYTHONPATH": str(SAMPLE / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    if endpoint:
        env["OTEL_EXPORTER_OTLP_ENDPOINT"] = endpoint
    return subprocess.run(
        [sys.executable, "-m", "sample_product", "a", "b"], env=env, capture_output=True, text=True, check=True
    )


def test_the_sample_sends_otlp_when_the_endpoint_is_set(receiver: tuple[str, list[tuple[str, bytes]]]) -> None:
    endpoint, bodies = receiver
    assert run_sample(endpoint).stdout.strip() == "2"
    (path, body), *_ = bodies
    assert path == "/v1/traces"
    request = ExportTraceServiceRequest.FromString(body)
    (resource_spans,) = request.resource_spans
    resource = {a.key: a.value.string_value for a in resource_spans.resource.attributes}
    assert resource["service.name"] == "sample-product"
    assert resource["service.version"] == "0.1.0"
    assert resource["deployment.environment.name"] == "development"
    (span,) = [s for scope in resource_spans.scope_spans for s in scope.spans]
    assert span.name == "job count_words"
    assert [e.name for e in span.events] == ["gen_ai.evaluation.result"]


def test_the_sample_sends_nothing_without_an_endpoint(receiver: tuple[str, list[tuple[str, bytes]]]) -> None:
    _, bodies = receiver
    assert run_sample(None).stdout.strip() == "2"
    assert bodies == []
