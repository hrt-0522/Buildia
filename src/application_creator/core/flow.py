"""失敗したあとの進み方。決まった手順なのでプログラムで決める（基本設計書 7 節・11.2 節）。

- 同じフィンガープリントが 2 回続いたら、止めて人の確認待ちにする（直せていない）
- エミュレーター未対応は、コードを直す対象にしない（人の確認待ち）
- agent のノード：同じノードをやり直す（範囲の外の変更は捨ててある）
- tests_must_fail・merge：back_to のノードに戻る
- ci：CI のログを渡して back_to（実装）に戻る。1 試行 max_rounds 周 × max_attempts 試行。
  周を使い切ったら、実装の前の状態からやり直す（新しい試行）。試行も使い切ったら人の確認待ち
"""

from dataclasses import dataclass, field, replace
from typing import Literal

from application_creator.core.fingerprint import Fingerprint
from application_creator.core.plan import TaskSpec


@dataclass(frozen=True)
class Progress:
    """タスクの進み具合のうち、ノードの番号と状態の外にあるもの。状態（SQLite）に JSON で持つ。"""

    attempt: int = 1
    blames: int = 0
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
    review_rounds: dict[str, int] = field(default_factory=dict)
    conflicts: list[str] = field(default_factory=list)
    pr_base: str | None = None
    ci_missing_since: float | None = None
    ci_since: float | None = None  # このコミットで最初に CI を見た時刻（CI を待った時間。結果が出たら消す）
    issue_opened_at: float | None = None  # 入口の Issue を作った時刻（入口の Issue からマージまでの時間）
    ci_green_sha: str | None = None  # CI が通ったコミット（マージの SLO で、マージしたものと比べる）
    trace_id: str | None = None  # 今の試行のトレース（仕事の単位。#136）。試行が変わるか人の確認待ちで区切る
    trace_span: str | None = None  # そのトレースの根のスパン
    notes: list[str] = field(default_factory=list)
    docs_note: str = ""  # 実装役が返した、プロダクトの文書を直さなかった理由（PR の本文に入れる。#158）
    node_failures: dict[str, int] = field(default_factory=dict)  # ノードごとの落ちた回数（合格したら消す）


Action = Literal["retry", "back", "new_attempt", "human", "pass"]

MAX_REVIEW_ROUNDS = 2
MAX_NODE_FAILURES = 4  # フィンガープリントがぶれても、同じノードがこの回数落ちたら止める（CI は周と試行で数える）
MAX_BLAMES = 2  # 「テストが誤り」で戻すのは 2 回まで（実装役とテスト作成役が言い合いを続けないように）


@dataclass(frozen=True)
class Decision:
    action: Action
    node_index: int
    progress: Progress
    reason: str


def on_success(progress: Progress, node: str) -> Progress:
    """ノードが合格した。知らせは受け取られたので消す。落ちていたノードそのものが合格したら、失敗の続きも消す。"""
    counts = {k: v for k, v in progress.node_failures.items() if k != node}
    if progress.failed_node == node:
        return replace(progress, feedback="", last_fingerprint=None, failed_node=None, node_failures=counts)
    return replace(progress, feedback="", node_failures=counts)


def on_review(task: TaskSpec, node_index: int, progress: Progress, musts: list[str]) -> Decision:
    """レビューの指摘のうち「必須」が 0 件なら合格。残れば書いた役に直させる。2 周で直らなければ、記録して先へ進む。

    「必須」はレビュー役（モデル）が付けるので、レビューで止めるのは 2 周まで（基本設計書 7 節）。
    """
    node = task.nodes[node_index]
    if not musts:
        return Decision("pass", node_index, progress, f"{node.name}：必須の指摘なし")
    rounds = progress.review_rounds.get(node.name, 0)
    if rounds >= MAX_REVIEW_ROUNDS:
        notes = [*progress.notes, *(f"{node.name}：直らなかった指摘「{m}」" for m in musts)]
        return Decision(
            "pass", node_index, replace(progress, notes=notes), f"{node.name}：2 周で直らなかった。記録して進む"
        )
    feedback = "レビューの必須の指摘を直してください。\n" + "\n".join(f"- {m}" for m in musts)
    back = task.index_of(node.back_to) if node.back_to else node_index
    rounds_now = {**progress.review_rounds, node.name: rounds + 1}
    return Decision(
        "back", back, replace(progress, feedback=feedback, review_rounds=rounds_now), f"{node.name}：必須の指摘あり"
    )


def on_blame(task: TaskSpec, node_index: int, progress: Progress, explanation: str, tests: list[str]) -> Decision:
    """実装役が「テストが誤り」と返した。テスト作成役（blame_to）に戻して直させる。実装の前からやり直す。

    本当に誤りかはモデルに決めさせない。直したテストを、テストが先に落ちるゲートと CI が確かめる。
    """
    node = task.nodes[node_index]
    assert node.blame_to
    if progress.blames >= MAX_BLAMES:
        reason = f"テストの誤りの知らせが {MAX_BLAMES} 回を超えた（{node.name}）"
        return Decision("human", node_index, replace(progress, reason=reason), reason)
    listed = "\n".join(f"- {t}" for t in tests) or "- （名前の挙げられたテストなし）"
    feedback = (
        f"{node.name}（{node.role.name if node.role else node.name}）から、テストが誤っているという知らせ。"
        "確かめて、正しければテストを直す。テストが正しければ、変えずに、そう答える。\n\n"
        f"誤っているとされたテスト：\n{listed}\n\n{explanation}"
    )
    p = replace(
        progress,
        blames=progress.blames + 1,
        feedback=feedback,
        attempt_base=None,  # テストを直したあとの実装の前を、新しく覚え直す
        rounds=0,
        last_fingerprint=None,
        failed_node=None,
    )
    back = task.index_of(node.blame_to)
    return Decision("back", back, p, f"{node.name}：テストが誤りという知らせ。{task.nodes[back].name} に戻る")


def on_failure(  # noqa: PLR0911 - 規則ごとに決めて返す（上から順に読めるように）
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
    if node.kind != "ci":
        count = progress.node_failures.get(node.name, 0) + 1
        p = replace(p, node_failures={**progress.node_failures, node.name: count})
        if count >= MAX_NODE_FAILURES:
            return human(f"{node.name} が {count} 回落ちた（失敗の中身は毎回違う。最後は {fp.kind}）")
    if fp.kind == "emulator_unsupported":
        return human(f"エミュレーター（AWS Emulator）が未対応の操作（{', '.join(fp.signature)}）。コードでは直せない")
    if node.kind in ("agent", "pull_request", "sync", "plan", "interview", "research"):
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
