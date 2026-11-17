"""失敗したあとの進み方。決まった手順なのでプログラムで決める（基本設計書 7 節・11.2 節）。

- 同じフィンガープリントが 2 回続いたら、止めて人の確認待ちにする（直せていない）
- エミュレーター未対応は、コードを直す対象にしない（人の確認待ち）
- agent のノード：同じノードをやり直す（範囲の外の変更は捨ててある）
- tests_must_fail・merge：back_to のノードに戻る
- ci：CI のログを渡して back_to（実装）に戻る。1 試行 max_rounds 周 × max_attempts 試行。
  周を使い切ったら、実装の前の状態からやり直す（新しい試行）。試行も使い切ったら人の確認待ち
"""

from dataclasses import dataclass, replace
from typing import Literal

from baton.core.fingerprint import Fingerprint
from baton.core.plan import TaskSpec


@dataclass(frozen=True)
class Progress:
    """タスクの進み具合のうち、ノードの番号と状態の外にあるもの。状態（SQLite）に JSON で持つ。"""

    attempt: int = 1
    rounds: int = 0
    feedback: str = ""
    last_fingerprint: str | None = None
    failed_node: str | None = None
    attempt_base: str | None = None
    issue_number: int | None = None
    pr_number: int | None = None
    head_sha: str | None = None
    poll_at: float | None = None
    reason: str = ""


Action = Literal["retry", "back", "new_attempt", "human"]


@dataclass(frozen=True)
class Decision:
    action: Action
    node_index: int
    progress: Progress
    reason: str


def on_success(progress: Progress, node: str) -> Progress:
    """ノードが合格した。知らせは受け取られたので消す。落ちていたノードそのものが合格したら、失敗の続きも消す。"""
    if progress.failed_node == node:
        return replace(progress, feedback="", last_fingerprint=None, failed_node=None)
    return replace(progress, feedback="")


def on_failure(
    task: TaskSpec, node_index: int, progress: Progress, fp: Fingerprint, feedback: str, infra: bool = False
) -> Decision:
    """infra は、ランナーの側の失敗（GitHub との通信など）。CI の失敗として数えず、同じノードをあとでやり直す。"""
    node = task.nodes[node_index]
    p = replace(progress, feedback="" if infra else feedback, last_fingerprint=fp.id, failed_node=node.name)

    def human(reason: str) -> Decision:
        return Decision("human", node_index, replace(p, reason=reason), reason)

    if progress.last_fingerprint == fp.id and progress.failed_node == node.name:
        return human(f"同じ失敗が 2 回続いた（{fp.kind}）")
    if infra:
        return Decision("retry", node_index, p, f"{node.name} を、あとでやり直す（ランナーの側の失敗）")
    if fp.kind == "emulator_unsupported":
        return human(f"エミュレーター（AWS Emulator）が未対応の操作（{', '.join(fp.signature)}）。コードでは直せない")
    if node.kind in ("agent", "pull_request"):
        return Decision("retry", node_index, p, f"{node.name} をやり直す")
    back = task.index_of(node.back_to) if node.back_to else node_index
    if node.kind != "ci":
        return Decision("back", back, p, f"{node.name} が落ちたので {task.nodes[back].name} に戻る")
    return _ci_failure(task, node_index, back, progress, p)


def _ci_failure(task: TaskSpec, node_index: int, back: int, progress: Progress, p: Progress) -> Decision:
    """1 試行 max_rounds 周 × max_attempts 試行。"""
    rounds = progress.rounds + 1
    if rounds < task.max_rounds:
        return Decision("back", back, replace(p, rounds=rounds), f"CI が落ちた。{rounds} 周目を直す")
    if progress.attempt < task.max_attempts:
        nxt = replace(p, attempt=progress.attempt + 1, rounds=0)
        return Decision("new_attempt", back, nxt, f"{progress.attempt} 試行目を使い切った。実装の前からやり直す")
    return Decision(
        "human", node_index, replace(p, rounds=rounds, reason="CI の上限に達した"), "CI の上限（周と試行）に達した"
    )
