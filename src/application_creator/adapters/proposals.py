"""設定の直しの案と本番の設定のファイル（docs/evaluation.md の「設定の直しの案と採用」、M17・#119）。

- 案：<root>/proposals/<ID>.json。評価（application_creator.evaluation）が出し、人が採用か見送りを決める
- 本番の設定の差分：<root>/config/active.json。書くのは adopt（人の採用）と rollback（人の巻き戻し）だけ。
  ランナーは起きるときに読むだけ（runner/__main__.py）
- 記録：<root>/config/audit.jsonl（1 行 1 つ。消さない）

どのファイルも、一時ファイルに書いてから置き換える。書き換えは 1 つずつ（同じ置き場所のロックファイル）。
"""

import fcntl
import os
import re
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from application_creator.core.proposals import (
    PROPOSAL_ID,
    ActiveConfig,
    AuditEntry,
    Proposal,
    production_version,
)

PROPOSALS = "proposals"
CONFIG = "config"
ACTIVE_FILE = "active.json"
AUDIT_FILE = "audit.jsonl"
_ID = re.compile(PROPOSAL_ID)
_lock = threading.Lock()


class ProposalError(ValueError):
    """採用・見送り・巻き戻しができない（理由は文）。"""


class StaleEvidence(ProposalError):
    """案の基準が、今の本番の設定と違う（根拠が古い）。"""


def proposal_path(root: Path, proposal_id: str) -> Path | None:
    if not _ID.match(proposal_id):
        return None
    return root / PROPOSALS / f"{proposal_id}.json"


def active_path(root: Path) -> Path:
    return root / CONFIG / ACTIVE_FILE


def audit_path(root: Path) -> Path:
    return root / CONFIG / AUDIT_FILE


def _write(path: Path, text: str) -> None:
    """一時ファイルに書いてから置き換える（途中で止まっても、半端なファイルを残さない）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


@contextmanager
def _locked(root: Path) -> Iterator[None]:
    """同じ置き場所の書き換えを 1 つずつにする（サーバーのスレッドどうしと、評価のプロセスとの間）。"""
    folder = root / CONFIG
    folder.mkdir(parents=True, exist_ok=True)
    with _lock, open(folder / ".lock", "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def load(root: Path, proposal_id: str) -> Proposal | None:
    path = proposal_path(root, proposal_id)
    if path is None:
        return None
    try:
        return Proposal.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError):
        return None


def listed(root: Path) -> list[Proposal]:
    """案の一覧。新しい順。形の合わないものは飛ばす。"""
    folder = root / PROPOSALS
    if not folder.is_dir():
        return []
    found = [load(root, p.stem) for p in sorted(folder.glob("*.json"))]
    return sorted((p for p in found if p is not None), key=lambda p: (p.created_at, p.id), reverse=True)


def save_new(root: Path, proposal: Proposal) -> bool:
    """新しい案を置く。同じ ID の案がもうあれば置かない（人が決めたことを上書きしない）。置いたら True。"""
    path = proposal_path(root, proposal.id)
    if path is None:
        raise ProposalError(f"案の ID の形が違う：{proposal.id}")
    with _locked(root):
        if path.exists():
            return False
        _write(path, proposal.model_dump_json(indent=2) + "\n")
        return True


def active(root: Path) -> ActiveConfig | None:
    """本番の設定の差分。無ければ None（コードの設定のまま）。形が合わなければ例外（黙って本番を変えない）。"""
    path = active_path(root)
    if not path.exists():
        return None
    return ActiveConfig.model_validate_json(path.read_text(encoding="utf-8"))


def current_version(root: Path, snapshot: dict[str, Any]) -> str:
    """今の本番の設定のバージョン（コードの設定に、active.json の差分を当てたもの）。"""
    now = active(root)
    return production_version(snapshot, now.diff if now else None)


def audit(root: Path) -> list[AuditEntry]:
    path = audit_path(root)
    if not path.exists():
        return []
    return [AuditEntry.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _append_audit(root: Path, entry: AuditEntry) -> None:
    path = audit_path(root)
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    _write(path, old + entry.model_dump_json() + "\n")


def _decidable(root: Path, proposal_id: str) -> Proposal:
    proposal = load(root, proposal_id)
    if proposal is None:
        raise LookupError(proposal_id)
    if proposal.status != "proposed":
        raise ProposalError(f"この案はもう決まっている（{proposal.status}）")
    return proposal


def _supersede_others(root: Path, keep: str, version: str, at: float) -> None:
    """本番の設定が変わったので、基準が今の本番と違う、まだ決まっていない案を「古くなった」にする。"""
    for other in listed(root):
        if other.id != keep and other.status == "proposed" and other.baseline_version != version:
            path = proposal_path(root, other.id)
            assert path is not None
            _write(path, other.model_copy(update={"status": "superseded", "decided_at": at}).model_dump_json(indent=2))


def adopt(
    root: Path,
    proposal_id: str,
    *,
    snapshot: dict[str, Any],
    decided_by: str,
    at: float,
    note: str | None = None,
    accept_fake_evidence: bool = False,
) -> Proposal:
    """人が案を採用する：本番の設定の差分（active.json）を案の差分にする。本番を変えるのはここと rollback だけ。

    案の基準のバージョンが今の本番と違えば断る（StaleEvidence。根拠が古い）。作り物の役の実験から出た案は、
    accept_fake_evidence が無ければ断る。採用は、ランナー（fleet）が次に起きたときに効く。
    """
    with _locked(root):
        proposal = _decidable(root, proposal_id)
        before = active(root)
        current = production_version(snapshot, before.diff if before else None)
        if proposal.baseline_version != current:
            raise StaleEvidence(
                f"案の基準（{proposal.baseline_version}）が今の本番の設定（{current}）と違う。"
                "今の本番を基準にして、実験をやり直す"
            )
        if proposal.fake and not accept_fake_evidence:
            raise ProposalError(
                "作り物の役の実験から出た案。本物の役の良し悪しは分からない。分かったうえでなら確かめて採用する"
            )
        after = production_version(snapshot, proposal.diff)
        _write(
            active_path(root),
            ActiveConfig(
                name=proposal.candidate,
                diff=proposal.diff,
                proposal_id=proposal.id,
                adopted_at=at,
                decided_by=decided_by,
                previous=before.model_copy(update={"previous": None}) if before else None,
            ).model_dump_json(indent=2)
            + "\n",
        )
        decided = proposal.model_copy(
            update={"status": "adopted", "decided_at": at, "decided_by": decided_by, "note": note}
        )
        path = proposal_path(root, proposal.id)
        assert path is not None
        _write(path, decided.model_dump_json(indent=2) + "\n")
        _append_audit(
            root,
            AuditEntry(
                at=at,
                action="adopt",
                proposal_id=proposal.id,
                decided_by=decided_by,
                from_version=current,
                to_version=after,
                note=note,
            ),
        )
        _supersede_others(root, proposal.id, after, at)
        return decided


def reject(
    root: Path, proposal_id: str, *, snapshot: dict[str, Any], decided_by: str, at: float, note: str | None = None
) -> Proposal:
    """人が案を見送る。本番の設定は変えない。"""
    with _locked(root):
        proposal = _decidable(root, proposal_id)
        current = current_version(root, snapshot)
        decided = proposal.model_copy(
            update={"status": "rejected", "decided_at": at, "decided_by": decided_by, "note": note}
        )
        path = proposal_path(root, proposal.id)
        assert path is not None
        _write(path, decided.model_dump_json(indent=2) + "\n")
        _append_audit(
            root,
            AuditEntry(
                at=at,
                action="reject",
                proposal_id=proposal.id,
                decided_by=decided_by,
                from_version=current,
                to_version=current,
                note=note,
            ),
        )
        return decided


def rollback(
    root: Path, *, snapshot: dict[str, Any], decided_by: str, at: float, note: str | None = None
) -> ActiveConfig | None:
    """人が本番の設定を 1 つ前に戻す。戻した先（None ならコードの設定のまま）を返す。戻すものが無ければ ProposalError。

    戻すのは 1 段だけ（戻したあとの設定からは、もう戻せない）。採用していた案は「巻き戻した」にする。
    """
    with _locked(root):
        now = active(root)
        if now is None or now.proposal_id is None:
            raise ProposalError("戻すものが無い（本番はコードの設定のまま）")
        if now.rolled_back:
            raise ProposalError("もう 1 段戻してある。さらに前に戻すときは、その設定の案を採用し直す")
        before = production_version(snapshot, now.diff)
        restored = now.previous
        if restored is None:
            active_path(root).unlink()
        else:
            _write(
                active_path(root),
                restored.model_copy(update={"previous": None, "rolled_back": True}).model_dump_json(indent=2) + "\n",
            )
        after = production_version(snapshot, restored.diff if restored else None)
        if (proposal := load(root, now.proposal_id)) is not None and proposal.status == "adopted":
            path = proposal_path(root, proposal.id)
            assert path is not None
            _write(path, proposal.model_copy(update={"status": "rolled_back"}).model_dump_json(indent=2) + "\n")
        _append_audit(
            root,
            AuditEntry(
                at=at,
                action="rollback",
                proposal_id=now.proposal_id,
                decided_by=decided_by,
                from_version=before,
                to_version=after,
                note=note,
            ),
        )
        return restored
