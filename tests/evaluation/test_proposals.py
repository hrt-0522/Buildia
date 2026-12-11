"""評価の結果から設定の直しの案が出て、人が採用したときだけ本番が変わる（M17 の完了の条件、#119）。

作り物の役で、端から端まで通す：今の本番は sloppy の差分（見えるテストだけ通す台本）。実験で sloppy（基準）と
careful（正しく解く台本）を比べ、プログラムが careful を案にする。案を出しても本番は変わらない。人が API で
採用すると、ランナーが次に起きたとき、新しい設定のバージョンで記録し、役の指示に差分が当たる。
"""

import json
import logging
from pathlib import Path

import pytest

from application_creator.adapters import proposals as store
from application_creator.core.models import FakeAction, RoleSpec, RunRecord, RunSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.core.proposals import ActiveConfig, production_version
from application_creator.evaluation.__main__ import main as eval_main
from application_creator.evaluation.harness import run_experiment
from application_creator.evaluation.inline import InlineChecker, InlineExecutor
from application_creator.evaluation.proposals import propose
from application_creator.evaluation.suites import DEFAULT_EVALS, SuiteError, load_config
from application_creator.roles import config_snapshot
from application_creator.runner import __main__ as runner_main
from application_creator.server.app import create_root_app
from tests.helpers import RecordingTelemetry, make_repo
from tests.server.signin import signed_in

PROMPTS: list[str] = []


class Recording(InlineExecutor):
    """役に渡した指示を残す（ランナーが本番の差分を当てたかを見る）。"""

    def __call__(self, spec: RunSpec, worktree: Path, run_dir: Path) -> RunRecord:
        PROMPTS.append(spec.prompt)
        return super().__call__(spec, worktree, run_dir)


def start_runner(root: Path, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> RecordingTelemetry:
    """ランナーを起こす（run。置き場所は root）。記録の口は差し替えて、付けた設定のバージョンを見る。"""
    sink = RecordingTelemetry()
    monkeypatch.setattr(runner_main, "from_env", lambda *_a, **_k: sink)
    PROMPTS.clear()
    repo = make_repo(tmp / f"repo-{len(list(tmp.iterdir()))}")
    role = RoleSpec(name="実装役", writable=["src/*"])
    plan = Plan(
        plan_id="F001",
        tasks=[
            TaskSpec(
                task_id="T1",
                nodes=[
                    NodeSpec(
                        name="implement",
                        role=role,
                        prompt="作る",
                        fake_script=[FakeAction(kind="write", path="src/a.py", content="a")],
                    )
                ],
            )
        ],
    )
    plan_file = tmp / "plan.json"
    plan_file.write_text(plan.model_dump_json(), encoding="utf-8")
    # run の置き場所（home）が、本番の設定の置き場所。ここでは root と同じにする。状態は毎回新しくする
    for old in root.glob("state.db*"):
        old.unlink()
    code = runner_main.main(
        [
            "run",
            "--plan",
            str(plan_file),
            "--repo",
            str(repo),
            "--home",
            str(root),
            "--executor",
            "tests.evaluation.test_proposals:Recording",
        ]
    )
    assert code == 0
    return sink


def stamped(sink: RecordingTelemetry) -> set[str | None]:
    return {stamp.config_version for _, stamp, _ in sink.spans}


@pytest.fixture(scope="module")
def experiment(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    root = tmp_path_factory.mktemp("m17")
    sloppy = load_config(DEFAULT_EVALS, "sloppy")
    # 前に人が採用していた本番の設定（sloppy の差分）。テストの準備なので直接置く
    (root / "config").mkdir()
    (root / "config" / "active.json").write_text(
        ActiveConfig(
            name="sloppy", diff=sloppy.diff, proposal_id=None, adopted_at=0, decided_by="test"
        ).model_dump_json(),
        encoding="utf-8",
    )
    results = run_experiment(
        evals=DEFAULT_EVALS,
        suite="starter@v1",
        configs=["sloppy", "careful"],
        problems=["slugify-issue"],
        root=root,
        fake=True,
        backend=InlineChecker(),
        poll_s=0.01,
    )
    return root, results.experiment_id


def test_a_better_config_becomes_a_proposal_and_production_changes_only_on_adoption(
    experiment: tuple[Path, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="application_creator")
    root, experiment_id = experiment
    active_before = (root / "config" / "active.json").read_bytes()
    snapshot = config_snapshot()
    sloppy, careful = load_config(DEFAULT_EVALS, "sloppy"), load_config(DEFAULT_EVALS, "careful")
    old_version = production_version(snapshot, sloppy.diff)
    new_version = production_version(snapshot, careful.diff)

    # ランナーは今の本番（sloppy）のバージョンで記録する
    assert stamped(start_runner(root, tmp_path, monkeypatch)) == {old_version}
    assert "最小にする" in PROMPTS[0]

    considered = propose(root=root, evals=DEFAULT_EVALS, experiment_id=experiment_id, baseline="sloppy")
    [c] = considered
    assert c.proposal is not None, c.judgement.reasons
    assert c.saved
    assert c.proposal.evidence.improved == ["hidden_tests"]
    [problem] = c.proposal.evidence.problems
    assert problem.problem == "slugify-issue"
    assert problem.delta.hidden_tests > 0
    assert problem.delta.gate_leak == -1
    assert (c.proposal.baseline_version, c.proposal.candidate_version) == (old_version, new_version)

    # 案を出しても（もう一度出しても）本番は変わらない。ランナーも前のまま
    propose(root=root, evals=DEFAULT_EVALS, experiment_id=experiment_id, baseline="sloppy")
    assert (root / "config" / "active.json").read_bytes() == active_before
    assert stamped(start_runner(root, tmp_path, monkeypatch)) == {old_version}

    # 人が API で採用する（作り物の実験なので、分かったうえでの確かめを付ける）
    client = signed_in(create_root_app(root), scopes=("read", "operate", "admin"))
    res = client.post(f"/api/v1/proposals/{c.proposal.id}/adopt", json={"accept_fake_evidence": True})
    assert res.status_code == 200, res.text
    assert client.get("/api/v1/config").json()["version"] == new_version

    # ランナーが次に起きると、新しい設定のバージョンで記録し、役の指示に careful の差分が当たる
    assert stamped(start_runner(root, tmp_path, monkeypatch)) == {new_version}
    assert "端の場合" in PROMPTS[0]
    assert "最小にする" not in PROMPTS[0]
    assert (root / "telemetry" / "configs" / f"{new_version}.json").exists()
    log = caplog.text
    assert f"差分 careful（採用した案 {c.proposal.id}）を当てる。設定のバージョン {new_version}" in log
    assert [e.action for e in store.audit(root)] == ["adopt"]


def test_a_worse_config_is_not_proposed(tmp_path: Path) -> None:
    root = tmp_path
    run_experiment(
        evals=DEFAULT_EVALS,
        suite="starter@v1",
        configs=["baseline", "sloppy"],
        problems=["slugify-issue"],
        root=root,
        fake=True,
        backend=InlineChecker(),
        poll_s=0.01,
        experiment_id="worse",
    )
    [c] = propose(root=root, evals=DEFAULT_EVALS, experiment_id="worse")
    assert c.proposal is None
    assert "slugify-issue：受け入れテストの点が下がった" in c.judgement.reasons
    assert store.listed(root) == []
    assert not (root / "config").exists() or not (root / "config" / "active.json").exists()


def test_a_changed_config_file_is_not_trusted(experiment: tuple[Path, str], tmp_path: Path) -> None:
    root, experiment_id = experiment
    evals = tmp_path / "evals"
    (evals / "configs").mkdir(parents=True)
    for name in ("sloppy", "careful"):
        data = json.loads((DEFAULT_EVALS / "configs" / f"{name}.json").read_text(encoding="utf-8"))
        if name == "careful":
            data["diff"]["prompt_additions"]["実装役"] = "書き換えた"
        (evals / "configs" / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(SuiteError, match="実験のときと違う"):
        propose(root=root, evals=evals, experiment_id=experiment_id, baseline="sloppy")


def test_the_cli_proposes_after_a_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = eval_main(
        [
            "run",
            "--suite",
            "starter@v1",
            "--config",
            "baseline",
            "--config",
            "fewer-attempts",
            "--problem",
            "slugify-issue",
            "--fake",
            "--poll-s",
            "0.01",
            "--root",
            str(tmp_path),
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "案にしない\tfewer-attempts" in out
    assert store.listed(tmp_path) == []
    assert eval_main(["propose", "--experiment", "nothing", "--root", str(tmp_path)]) == 2
