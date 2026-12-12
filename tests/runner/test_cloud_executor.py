"""役をクラウドのセッションで動かす道具（M19 #195、基本設計書 9.5）。

本物の予定タスクの代わりに FakeSession を使う。起こされると origin（裸のリポジトリ）から指示書の枝を取り、
役の代わりにファイルを書き、result.json と一緒に結果の枝へ push する。クラウドのセッションと同じ動き。
"""

import json
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

from buildia.adapters.cloud_sessions import FireOutcome, parse_fire
from buildia.adapters.state import StateStore
from buildia.core.cloud_budget import FireBudget
from buildia.core.cloud_task import RESULT_FILE, TASK_FILE, CloudTask, result_branch
from buildia.core.models import RoleSpec, RunSpec
from buildia.core.plan import NodeSpec, Plan, TaskSpec
from buildia.runner.cloud import CloudSessionExecutor, fire_text
from buildia.runner.loop import Runner
from tests.helpers import FakeForge, InlineChecker, RecordingTelemetry, make_origin

Behave = Callable[[Path, CloudTask], None]
IDENT = ["-c", "user.name=s", "-c", "user.email=s@example.com"]


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def write(path: str, content: str) -> Behave:
    def act(clone: Path, _task: CloudTask) -> None:
        (clone / path).parent.mkdir(parents=True, exist_ok=True)
        (clone / path).write_text(content)

    return act


class FakeSession:
    """予定タスクの代わり。fire の文から枝を読み、役の代わりに behave をして、結果の枝に push する。"""

    def __init__(self, origin: Path, work: Path, behave: Behave | dict[str, Behave] | None, status: str = "completed"):
        self.origin, self.work, self.behave, self.status = origin, work, behave, status
        self.texts: list[str] = []

    def fire(self, text: str) -> FireOutcome:
        self.texts.append(text)
        fields = dict(line.split(": ", 1) for line in text.splitlines() if ": " in line)
        if self.behave is None:
            return FireOutcome("started", session_id="cse_x")
        clone = self.work / f"s{len(self.texts)}"
        subprocess.run(["git", "clone", "-q", "-b", fields["task_branch"], str(self.origin), str(clone)], check=True)
        task = CloudTask.model_validate_json((clone / TASK_FILE).read_text())
        behave = self.behave if callable(self.behave) else self.behave[task.role]
        behave(clone, task)
        result = {"run_id": task.run_id, "status": self.status, "summary": "した", "model": "claude-opus-5-5"}
        (clone / RESULT_FILE).write_text(json.dumps(result))
        git(clone, "add", "-A")
        git(clone, *IDENT, "commit", "-q", "-m", "result")
        git(clone, "push", "-q", "origin", f"HEAD:refs/heads/{fields['result_branch']}")
        return FireOutcome("started", session_id="cse_x", session_url="https://claude.ai/code/cse_x")


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def setup(tmp_path: Path) -> tuple[Path, Path]:
    origin, repo = make_origin(tmp_path, {"src/calc.py": "def add(a, b):\n    return a + b\n"})
    return origin, repo


def spec(writable: list[str] | None = None) -> RunSpec:
    role = RoleSpec(name="implementer", writable=writable or ["src/*"])
    return RunSpec(run_id="T1-implement", task_id="T1", role=role, prompt="掛け算を足す")


def executor(session: object, clock: Clock | None = None) -> CloudSessionExecutor:
    clock = clock or Clock()
    return CloudSessionExecutor(session, InlineChecker(), poll_s=1, time_limit_min=1, clock=clock, sleep=clock.sleep)  # type: ignore[arg-type]


def test_a_session_result_lands_in_the_worktree_and_passes(tmp_path: Path) -> None:
    origin, repo = setup(tmp_path)
    session = FakeSession(origin, tmp_path / "s", write("src/mul.py", "def mul(a, b):\n    return a * b\n"))
    record = executor(session)(spec(), repo, tmp_path / "run")
    assert record.verdict == "passed"
    assert record.changed_files == ["src/mul.py"]
    assert record.summary == "した"
    assert not (repo / ".ac-task").exists()  # 指示書と結果は作業ツリーに入れない
    assert session.texts == [fire_text(CloudTask.model_validate_json((tmp_path / "run" / "task.json").read_text()))]
    task = json.loads((tmp_path / "run" / "task.json").read_text())
    assert task["base_commit"] == git(repo, "rev-parse", "HEAD")


def test_a_cloud_run_records_where_it_ran_and_cleans_up_its_branches(tmp_path: Path) -> None:
    origin, repo = setup(tmp_path)
    session = FakeSession(origin, tmp_path / "s", write("src/mul.py", "x = 1\n"))
    record = executor(session)(spec(), repo, tmp_path / "run")
    assert record.executor == "cloud"
    assert record.session_url == "https://claude.ai/code/cse_x"
    saved = json.loads((tmp_path / "run" / "record.json").read_text())
    assert saved["session_url"] == "https://claude.ai/code/cse_x"
    heads = git(origin, "for-each-ref", "--format=%(refname)", "refs/heads/")
    assert "claude/" not in heads  # 取り込んだら結果の枝を消す
    assert "ac/task-" not in heads


def test_the_run_span_carries_the_executor_and_session(tmp_path: Path) -> None:
    origin, repo = make_origin(tmp_path, FILES)
    tester = RoleSpec(name="tester", writable=["tests/*"])
    session = FakeSession(origin, tmp_path / "s", {"tester": write("tests/test_mul.py", TEST)})
    one = TaskSpec(task_id="T1", title="t", nodes=[NodeSpec(name="tests", role=tester, prompt="書く")])
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[one]))
    sink = RecordingTelemetry()
    forge = FakeForge(origin, CI)
    Runner(
        store=store, repo=repo, home=home, executor=executor(session), forge=forge, poll_s=0.05, telemetry=sink
    ).run()
    (span,) = [s for s, _, _ in sink.spans if s.name.startswith("run ")]
    assert span.attributes["app_creator.executor"] == "cloud"
    assert span.attributes["app_creator.cloud.session_url"] == "https://claude.ai/code/cse_x"


def test_writing_outside_the_role_is_out_of_scope(tmp_path: Path) -> None:
    origin, repo = setup(tmp_path)
    session = FakeSession(origin, tmp_path / "s", write(".github/workflows/x.yml", "on: push\n"))
    record = executor(session)(spec(), repo, tmp_path / "run")
    assert record.verdict == "out_of_scope"
    assert record.out_of_scope == [".github/workflows/x.yml"]
    assert not (repo / ".github").exists()  # 変更は捨てる


def test_rewriting_the_task_file_is_refused(tmp_path: Path) -> None:
    origin, repo = setup(tmp_path)
    session = FakeSession(origin, tmp_path / "s", write(TASK_FILE, "{}"))
    record = executor(session)(spec(), repo, tmp_path / "run")
    assert record.verdict == "container_error"
    assert "指示書の場所" in (tmp_path / "run" / "container.log").read_text()


def test_no_result_within_the_time_limit_times_out(tmp_path: Path) -> None:
    origin, repo = setup(tmp_path)
    record = executor(FakeSession(origin, tmp_path / "s", None))(spec(), repo, tmp_path / "run")
    assert record.verdict == "container_error"
    assert "結果の枝が来ない" in (tmp_path / "run" / "container.log").read_text()


def test_a_stale_result_branch_is_removed_before_firing(tmp_path: Path) -> None:
    origin, repo = setup(tmp_path)
    git(repo, "push", "-q", "origin", f"HEAD:refs/heads/{result_branch('T1-implement')}")
    record = executor(FakeSession(origin, tmp_path / "s", None))(spec(), repo, tmp_path / "run")
    assert record.verdict == "container_error"  # 前の回の枝を結果と取り違えない


class Refusing:
    def __init__(self, outcome: FireOutcome) -> None:
        self.outcome = outcome

    def fire(self, text: str) -> FireOutcome:
        return self.outcome


def test_fire_rate_limit_waits_like_the_plan_quota(tmp_path: Path) -> None:
    _, repo = setup(tmp_path)
    record = executor(Refusing(FireOutcome("rate_limited", retry_after_s=120)))(spec(), repo, tmp_path / "run")
    assert record.verdict == "rate_limited"
    assert record.resets_at is not None


def test_a_bad_key_is_an_agent_error(tmp_path: Path) -> None:
    _, repo = setup(tmp_path)
    record = executor(Refusing(FireOutcome("unauthorized", detail="401")))(spec(), repo, tmp_path / "run")
    assert record.verdict == "agent_error"
    assert "unauthorized" in record.summary


def test_fire_answers_become_types() -> None:
    ok = parse_fire(
        200, {"claude_code_session_id": "cse_1", "claude_code_session_url": "u", "type": "routine_fire"}, None
    )
    assert (ok.kind, ok.session_id, ok.session_url) == ("started", "cse_1", "u")
    assert parse_fire(429, {}, "30").retry_after_s == 30
    assert parse_fire(429, {}, None).retry_after_s == 3600
    assert parse_fire(401, {}, None).kind == "unauthorized"
    assert parse_fire(500, {"error": "x"}, None).kind == "refused"


CI = "python -m pytest -q -p no:cacheprovider"
FILES = {
    "src/calc.py": "def add(a, b):\n    return a + b\n",
    "tests/__init__.py": "",
    "conftest.py": "import sys\nsys.path.insert(0, 'src')\n",
}
TEST = "from calc import mul\n\ndef test_mul():\n    assert mul(3, 4) == 12\n"
GOOD = "def add(a, b):\n    return a + b\n\ndef mul(a, b):\n    return a * b\n"


def test_a_task_graph_runs_to_main_with_cloud_sessions(tmp_path: Path) -> None:
    origin, repo = make_origin(tmp_path, FILES)
    tester = RoleSpec(name="tester", writable=["tests/*"])
    implementer = RoleSpec(name="implementer", writable=["*"], protected=["tests", ".github"])
    session = FakeSession(
        origin, tmp_path / "s", {"tester": write("tests/test_mul.py", TEST), "implementer": write("src/calc.py", GOOD)}
    )
    spec = TaskSpec(
        task_id="T1",
        title="掛け算を足す",
        nodes=[
            NodeSpec(name="tests", role=tester, prompt="テストを書く"),
            NodeSpec(name="tests-fail", kind="tests_must_fail", command=CI, back_to="tests"),
            NodeSpec(name="implement", role=implementer, prompt="実装する"),
            NodeSpec(name="pr", kind="pull_request"),
            NodeSpec(name="ci", kind="ci", back_to="implement"),
            NodeSpec(name="merge", kind="merge", back_to="ci"),
        ],
    )
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[spec]))
    forge = FakeForge(origin, CI)
    Runner(store=store, repo=repo, home=home, executor=executor(session), forge=forge, poll_s=0.05).run()
    assert store.tasks()[0].status == "done"
    assert git(origin, "show", "main:src/calc.py") + "\n" == GOOD
    assert git(origin, "show", "main:tests/test_mul.py") + "\n" == TEST
    assert len(session.texts) == 2
    assert ".ac-task" not in git(origin, "ls-tree", "-r", "--name-only", "main")


def test_the_hourly_budget_stops_firing_and_waits_like_the_quota(tmp_path: Path) -> None:
    _, repo = setup(tmp_path)
    session = Refusing(FireOutcome("started"))
    clock = Clock()
    run = CloudSessionExecutor(
        session,
        InlineChecker(),
        poll_s=1,
        time_limit_min=1,
        clock=clock,
        sleep=clock.sleep,
        budget=FireBudget(per_hour=0),
    )
    record = run(spec(), repo, tmp_path / "run")
    assert record.verdict == "rate_limited"
    assert record.resets_at is not None
    assert "1 時間" in record.summary


def test_no_more_than_the_session_limit_run_at_once(tmp_path: Path) -> None:
    origin, _ = setup(tmp_path)
    repos = [make_origin(tmp_path / f"r{i}", {"a.txt": "a\n"})[1] for i in range(2)]
    started, release = threading.Event(), threading.Event()
    seen: list[str] = []

    class Slow(FakeSession):
        def fire(self, text: str) -> FireOutcome:
            seen.append(text)
            started.set()
            release.wait(5)
            return FireOutcome("refused", detail="x")

    run = CloudSessionExecutor(Slow(origin, tmp_path / "s", None), InlineChecker(), max_sessions=1)
    first = threading.Thread(target=run, args=(spec(), repos[0], tmp_path / "run1"))
    first.start()
    assert started.wait(5)
    second = threading.Thread(target=run, args=(spec(), repos[1], tmp_path / "run2"))
    second.start()
    second.join(0.5)
    assert len(seen) == 1  # 枠が空くまで 2 つめは起こさない
    release.set()
    first.join(5)
    second.join(5)
    assert len(seen) == 2


def test_git_runs_with_the_runner_credentials(tmp_path: Path) -> None:
    # 本物では origin は https://github.com/…。認証は環境変数（http.extraheader）で git に渡す。
    # ここでは同じ仕組みで、環境変数の insteadOf が無いと届かない URL にして確かめる
    origin, repo = setup(tmp_path)
    fake = "https://example.invalid/repo.git"
    git(repo, "remote", "set-url", "origin", fake)
    env = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{origin}.insteadOf", "GIT_CONFIG_VALUE_0": fake}
    session = FakeSession(origin, tmp_path / "s", write("src/mul.py", "x = 1\n"))
    clock = Clock()
    run = CloudSessionExecutor(
        session, InlineChecker(), poll_s=1, time_limit_min=1, clock=clock, sleep=clock.sleep, git_env=env
    )
    assert run(spec(), repo, tmp_path / "run").verdict == "passed"
