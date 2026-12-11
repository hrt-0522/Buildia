"""設定の直しの案と本番の設定の API（/api/v1/proposals・/api/v1/config。docs/evaluation.md、M17・#119）。

案は評価（application_creator.evaluation）がプログラムで出す。ここでできるのは、人が案を読み、採用するか
見送るか、本番の設定を 1 つ前に戻すことだけ。本番の設定（<root>/config/active.json）を書くのは
adapters.proposals の adopt と rollback で、それを呼ぶのはこのファイルだけ。
"""

import time
from pathlib import Path
from typing import Annotated, Any

from fastapi import Path as PathParam
from fastapi import Request

from application_creator.adapters import proposals
from application_creator.core.config_diff import ConfigDiff
from application_creator.core.proposals import PROPOSAL_ID, Proposal
from application_creator.roles import config_snapshot
from application_creator.server import schemas as s
from application_creator.server.keys import Scope
from application_creator.server.problems import ApiError
from application_creator.server.product_api import Cursor, Limit, Root, paged, requirements, router

ProposalId = Annotated[str, PathParam(pattern=PROPOSAL_ID, description="案の ID")]

# 本番の設定を変える操作が求める鍵の範囲（docs/api.md#keys）
ADMIN_ONLY: Scope = "admin"


def _decided_by(request: Request) -> str:
    """決めた入口：鍵の名前（人の名前やメールは書かない。鍵の名前は入口の名前）。"""
    return str(request.state.key.name)


def _row(p: Proposal, current: str) -> s.ConfigProposal:
    data = p.model_dump()
    data["policy_version"] = p.policy.version
    data["stale"] = p.status == "proposed" and p.baseline_version != current
    del data["policy"], data["experiment_versions"]
    return s.ConfigProposal.model_validate(data)


def _current(root: Path) -> tuple[dict[str, Any], str]:
    snapshot = config_snapshot()
    return snapshot, proposals.current_version(root, snapshot)


@router.get("/proposals", **requirements("FR-32", tag="config"))
def list_proposals(root: Root, cursor: Cursor = None, limit: Limit = 50) -> s.ConfigProposalPage:
    """設定の直しの案の一覧（新しい順）。"""
    _, current = _current(root)
    return paged(s.ConfigProposalPage, [_row(p, current) for p in proposals.listed(root)], cursor, limit)


@router.get("/proposals/{proposal_id}", **requirements("FR-32", tag="config"))
def get_proposal(root: Root, proposal_id: ProposalId) -> s.ConfigProposal:
    """案 1 つと、その根拠（問題ごとの点の差）。"""
    found = proposals.load(root, proposal_id)
    if found is None:
        raise ApiError(404, f"{proposal_id} という案は無い")
    return _row(found, _current(root)[1])


def _decide(root: Path, proposal_id: str, act: Any) -> s.ConfigProposal:
    snapshot, _ = _current(root)
    try:
        decided = act(snapshot)
    except LookupError as exc:
        raise ApiError(404, f"{proposal_id} という案は無い") from exc
    except proposals.ProposalError as exc:
        raise ApiError(409, str(exc)) from exc
    return _row(decided, proposals.current_version(root, snapshot))


@router.post(
    "/proposals/{proposal_id}/adopt",
    responses={409: {"description": "もう決まっている案、基準が今の本番と違う案、作り物の実験の案（確かめなし）"}},
    **requirements("FR-32", tag="config", scope=ADMIN_ONLY),
)
def adopt_proposal(request: Request, root: Root, proposal_id: ProposalId, body: s.AdoptProposal) -> s.ConfigProposal:
    """案を採用する：本番の設定の差分を案の差分にする。ランナー（fleet）が次に起きたときに効く。"""
    return _decide(
        root,
        proposal_id,
        lambda snapshot: proposals.adopt(
            root,
            proposal_id,
            snapshot=snapshot,
            decided_by=_decided_by(request),
            at=time.time(),
            note=body.note,
            accept_fake_evidence=body.accept_fake_evidence,
        ),
    )


@router.post(
    "/proposals/{proposal_id}/reject",
    responses={409: {"description": "もう決まっている案"}},
    **requirements("FR-32", tag="config", scope=ADMIN_ONLY),
)
def reject_proposal(request: Request, root: Root, proposal_id: ProposalId, body: s.DecisionNote) -> s.ConfigProposal:
    """案を見送る。本番の設定は変えない。"""
    return _decide(
        root,
        proposal_id,
        lambda snapshot: proposals.reject(
            root, proposal_id, snapshot=snapshot, decided_by=_decided_by(request), at=time.time(), note=body.note
        ),
    )


def _production(root: Path) -> s.ProductionConfig:
    _, current = _current(root)
    now = proposals.active(root)
    diff = (now.diff if now else None) or ConfigDiff()
    return s.ProductionConfig.model_validate(
        {
            "version": current,
            "name": now.name if now else None,
            "proposal_id": now.proposal_id if now else None,
            "adopted_at": now.adopted_at if now else None,
            "decided_by": now.decided_by if now else None,
            "diff": diff.model_dump(),
            "can_roll_back": now is not None and now.proposal_id is not None and not now.rolled_back,
        }
    )


@router.get("/config", **requirements("FR-32", tag="config"))
def get_production_config(root: Root) -> s.ProductionConfig:
    """今の本番の設定（差分とバージョン）。"""
    return _production(root)


@router.post(
    "/config/rollback",
    responses={409: {"description": "戻すものが無い"}},
    **requirements("FR-32", tag="config", scope=ADMIN_ONLY),
)
def rollback_production_config(request: Request, root: Root, body: s.DecisionNote) -> s.ProductionConfig:
    """本番の設定を 1 つ前に戻す（採用を取り消す）。ランナー（fleet）が次に起きたときに効く。"""
    try:
        proposals.rollback(
            root, snapshot=config_snapshot(), decided_by=_decided_by(request), at=time.time(), note=body.note
        )
    except proposals.ProposalError as exc:
        raise ApiError(409, str(exc)) from exc
    return _production(root)
