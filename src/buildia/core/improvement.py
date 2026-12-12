"""継続的改善（基本設計書 11 節）の入口で受け渡す形と、入口での仕分け。

- 運用のシグナルは、プロダクトのリポジトリの Issue（ラベル `baton`）として入る。CI が立てた Issue には、
  落ちたワークフローの実行の印（`<!-- baton-run: <ID> -->`）がある。ランナーはそのログを取って、フィンガープリントを作る
- 仕分けはプログラムが決める（推論しない）：エミュレーター未対応・直している最中と同じ・直したものがまた出た・新しい
- 新しいものだけを改善項目（`K001` …）にする。起票役が、再現・期待・範囲を構造化した出力で返す
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import Field

from buildia.core.fingerprint import Fingerprint
from buildia.core.models import Model

IMPROVEMENT_ID = r"^K[0-9]{3,}$"
SIGNAL_LABEL = "buildia"
# 前の名前。今あるリポジトリと、そこに置いた定期のシグナルのひな形が使う（baton は #94 で移す）
OLD_SIGNAL_LABELS = ("application-creator", "baton")
SIGNAL_LABELS = (SIGNAL_LABEL, *OLD_SIGNAL_LABELS)
EMULATOR_LABEL = "emulator-unsupported"
RUN_MARKER = re.compile(r"<!--\s*baton-run:\s*(\d+)\s*-->")

Verdict = Literal["emulator_unsupported", "duplicate", "repeat", "new"]


def run_id_of(body: str) -> int | None:
    """Issue の本文にある、落ちたワークフローの実行の ID。人が書いた Issue には無い。"""
    found = RUN_MARKER.search(body or "")
    return int(found.group(1)) if found else None


SLO_MARKER = re.compile(r"<!--\s*(?:buildia|application-creator)-slo:\s*(\S+?)\s*-->")
SLO_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")


def slo_of(body: str) -> str | None:
    """SLO の予算の知らせ（ひな形の baton-slo.yml が立てる Issue）の、SLO の名前。読めない名前は None。"""
    found = SLO_MARKER.search(body or "")
    if not found or not SLO_NAME.fullmatch(found.group(1)) or ".." in found.group(1):
        return None
    return found.group(1)


EVAL_MARKER = re.compile(r"<!--\s*(?:buildia|application-creator)-eval:\s*(\S+?)\s*-->")
EVAL_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")


def eval_of(body: str) -> list[str] | None:
    """評価の回帰（ひな形の baton-evals.yml が立てる Issue）の、悪くなった項目の名前（並べ替えたもの）。

    読めなければ None。
    """
    found = EVAL_MARKER.search(body or "")
    if not found:
        return None
    names = found.group(1).split(",")
    if not all(EVAL_NAME.fullmatch(n) for n in names):
        return None
    return sorted(set(names))


@dataclass(frozen=True)
class KnownItem:
    issue: int
    fingerprint: str
    done: bool


def triage(fp: Fingerprint, known: list[KnownItem]) -> tuple[Verdict, int | None]:
    """入口の Issue を仕分ける。2 つ目は、つながる前の Issue の番号。

    - エミュレーター未対応：コードを直す改善項目にしない（要件 継続的改善）
    - 直している最中の改善項目と同じフィンガープリント：同じものとしてつなぐ
    - 直し終えた改善項目と同じフィンガープリント：同じ失敗の繰り返し。直さずに人の確認待ち
    """
    if fp.kind == "emulator_unsupported":
        return "emulator_unsupported", None
    same = [k for k in known if k.fingerprint == fp.id]
    if open_ := [k for k in same if not k.done]:
        return "duplicate", open_[-1].issue
    if same:
        return "repeat", same[-1].issue
    return "new", None


def improvement_ids(taken: set[str]) -> Iterator[str]:
    number = 1
    while True:
        candidate = f"K{number:03d}"
        if candidate not in taken:
            yield candidate
        number += 1


class ImprovementItem(Model):
    """起票役の出力（基本設計書 6 節）。ランナーが docs/baton/improvements/<ID>/item.md に書いて残す。"""

    kind: Literal["fix", "feature"] = Field(
        default="fix",
        description="直し（バグ・小さな変更）なら fix、機能の追加なら feature（v1.9、11.4 節）。"
        "feature はランナーが要件定義から流す。CI が立てた Issue は、いつも fix として扱われる",
    )
    actionable: bool = Field(
        description="コードを直せば解決するか。直せない（環境・外のサービス・情報が足りない）なら false"
    )
    title: str = Field(min_length=1, max_length=80, description="改善項目の短い名前（何を直すか）")
    reproduce: str = Field(description="再現の手順。どのテスト・コマンドで、どう落ちるか")
    expected: str = Field(description="期待する動き")
    scope: str = Field(description="直す範囲。触りそうなファイルと、触らないもの")
    reason: str = Field(default="", description="actionable が false のときの理由（人が読む）")


IMPROVEMENT_SCHEMA: dict[str, Any] = ImprovementItem.model_json_schema()


def item_markdown(issue: int, item: ImprovementItem) -> str:
    return (
        f"# {item.title}\n\n入口の Issue：#{issue}\n\n## 再現\n\n{item.reproduce}\n\n"
        f"## 期待\n\n{item.expected}\n\n## 範囲\n\n{item.scope}\n"
    )
