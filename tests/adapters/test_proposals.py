"""案と本番の設定のファイル（docs/evaluation.md の「設定の直しの案と採用」、#119）。

本番の設定（config/active.json）が変わるのは、人の採用と巻き戻しだけ。見送りでは変わらない。
"""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from application_creator.adapters import proposals as store
from application_creator.core.config_diff import ConfigDiff
from application_creator.core.proposals import Evidence, Proposal, ScoreMeans, production_version

SNAPSHOT: dict[str, Any] = {"models": {"default": "m", "research": "r"}, "limits": {"max_attempts": 2, "max_rounds": 2}}
CAREFUL = ConfigDiff(prompt_additions={"実装役": "端の場合を確かめる"})
FEWER = ConfigDiff.model_validate({"limits": {"max_attempts": 1}})
ZERO = ScoreMeans(hidden_tests=0, merged=0, attempts=0, stopped_for_human=0, gate_leak=0, cost_usd=0, duration_s=0)


def proposal(pid: str, diff: ConfigDiff = CAREFUL, baseline: ConfigDiff | None = None, fake: bool = False) -> Proposal:
    return Proposal(
        id=pid,
        experiment_id="e1",
        suite="starter@v1",
        fake=fake,
        created_at=1.0,
        policy={},  # type: ignore[arg-type]
        baseline="baseline",
        baseline_version=production_version(SNAPSHOT, baseline),
        candidate=pid,
        diff=diff,
        candidate_version=production_version(SNAPSHOT, diff),
        experiment_versions={},
        evidence=Evidence(problems=[], baseline=ZERO, candidate=ZERO, delta=ZERO, improved=["hidden_tests"]),
    )


def no_temp_files(root: Path) -> bool:
    return not [p for p in root.rglob("*.tmp")]


def test_a_new_proposal_does_not_overwrite_a_decided_one(tmp_path: Path) -> None:
    assert store.save_new(tmp_path, proposal("p1"))
    store.reject(tmp_path, "p1", snapshot=SNAPSHOT, decided_by="api", at=2.0)
    assert not store.save_new(tmp_path, proposal("p1"))
    assert store.load(tmp_path, "p1").status == "rejected"  # type: ignore[union-attr]
    assert [p.id for p in store.listed(tmp_path)] == ["p1"]
    assert store.load(tmp_path, "../x") is None


def test_adopting_writes_the_active_config_and_an_audit_line(tmp_path: Path) -> None:
    store.save_new(tmp_path, proposal("p1"))
    assert store.active(tmp_path) is None
    before = store.current_version(tmp_path, SNAPSHOT)
    decided = store.adopt(tmp_path, "p1", snapshot=SNAPSHOT, decided_by="api", at=5.0, note="良い")
    assert decided.status == "adopted"
    assert decided.decided_by == "api"
    active = store.active(tmp_path)
    assert active is not None
    assert active.diff == CAREFUL
    assert active.proposal_id == "p1"
    assert store.current_version(tmp_path, SNAPSHOT) == production_version(SNAPSHOT, CAREFUL) != before
    [entry] = store.audit(tmp_path)
    assert (entry.action, entry.from_version, entry.to_version) == ("adopt", before, decided.candidate_version)
    assert no_temp_files(tmp_path)


def test_a_stale_proposal_is_refused_and_changes_nothing(tmp_path: Path) -> None:
    store.save_new(tmp_path, proposal("p1"))
    store.save_new(tmp_path, proposal("p2", diff=FEWER))
    store.adopt(tmp_path, "p1", snapshot=SNAPSHOT, decided_by="api", at=5.0)
    # p2 の基準はコードの設定のまま。今の本番（p1）とは違うので、根拠が古い
    assert store.load(tmp_path, "p2").status == "superseded"  # type: ignore[union-attr]
    store.save_new(tmp_path, proposal("p3", diff=FEWER))  # 同じく古い基準で、後から出た案
    active = (tmp_path / "config" / "active.json").read_text(encoding="utf-8")
    with pytest.raises(store.StaleEvidence):
        store.adopt(tmp_path, "p3", snapshot=SNAPSHOT, decided_by="api", at=6.0)
    assert (tmp_path / "config" / "active.json").read_text(encoding="utf-8") == active
    assert store.load(tmp_path, "p3").status == "proposed"  # type: ignore[union-attr]
    assert len(store.audit(tmp_path)) == 1


def test_a_proposal_against_the_current_config_can_be_adopted(tmp_path: Path) -> None:
    store.save_new(tmp_path, proposal("p1"))
    store.adopt(tmp_path, "p1", snapshot=SNAPSHOT, decided_by="api", at=5.0)
    store.save_new(tmp_path, proposal("p2", diff=FEWER, baseline=CAREFUL))
    store.adopt(tmp_path, "p2", snapshot=SNAPSHOT, decided_by="api", at=6.0)
    active = store.active(tmp_path)
    assert active is not None
    assert active.diff == FEWER
    assert active.previous is not None
    assert active.previous.diff == CAREFUL


def test_a_fake_proposal_needs_an_explicit_acknowledgement(tmp_path: Path) -> None:
    store.save_new(tmp_path, proposal("p1", fake=True))
    with pytest.raises(store.ProposalError):
        store.adopt(tmp_path, "p1", snapshot=SNAPSHOT, decided_by="api", at=5.0)
    assert store.active(tmp_path) is None
    store.adopt(tmp_path, "p1", snapshot=SNAPSHOT, decided_by="api", at=5.0, accept_fake_evidence=True)
    assert store.active(tmp_path) is not None


def test_rejecting_changes_nothing_in_production(tmp_path: Path) -> None:
    store.save_new(tmp_path, proposal("p1"))
    store.reject(tmp_path, "p1", snapshot=SNAPSHOT, decided_by="api", at=5.0, note="要らない")
    assert not (tmp_path / "config" / "active.json").exists()
    [entry] = store.audit(tmp_path)
    assert entry.action == "reject"
    assert entry.from_version == entry.to_version
    with pytest.raises(store.ProposalError):
        store.adopt(tmp_path, "p1", snapshot=SNAPSHOT, decided_by="api", at=6.0)
    with pytest.raises(LookupError):
        store.adopt(tmp_path, "nothing", snapshot=SNAPSHOT, decided_by="api", at=6.0)


def test_rollback_restores_the_previous_config_once(tmp_path: Path) -> None:
    with pytest.raises(store.ProposalError):
        store.rollback(tmp_path, snapshot=SNAPSHOT, decided_by="api", at=1.0)
    store.save_new(tmp_path, proposal("p1"))
    store.adopt(tmp_path, "p1", snapshot=SNAPSHOT, decided_by="api", at=5.0)
    store.save_new(tmp_path, proposal("p2", diff=FEWER, baseline=CAREFUL))
    store.adopt(tmp_path, "p2", snapshot=SNAPSHOT, decided_by="api", at=6.0)
    restored = store.rollback(tmp_path, snapshot=SNAPSHOT, decided_by="api", at=7.0)
    assert restored is not None
    assert restored.diff == CAREFUL
    assert store.load(tmp_path, "p2").status == "rolled_back"  # type: ignore[union-attr]
    with pytest.raises(store.ProposalError):
        store.rollback(tmp_path, snapshot=SNAPSHOT, decided_by="api", at=8.0)
    assert [e.action for e in store.audit(tmp_path)] == ["adopt", "adopt", "rollback"]


def test_rollback_of_the_first_adoption_returns_to_the_code_config(tmp_path: Path) -> None:
    store.save_new(tmp_path, proposal("p1"))
    store.adopt(tmp_path, "p1", snapshot=SNAPSHOT, decided_by="api", at=5.0)
    assert store.rollback(tmp_path, snapshot=SNAPSHOT, decided_by="api", at=6.0) is None
    assert store.active(tmp_path) is None
    assert store.current_version(tmp_path, SNAPSHOT) == production_version(SNAPSHOT, None)


def test_a_broken_active_config_is_not_silently_ignored(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "active.json").write_text(json.dumps({"diff": "x"}), encoding="utf-8")
    with pytest.raises(ValidationError):
        store.active(tmp_path)
