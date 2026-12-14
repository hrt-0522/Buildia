"""憲章：どの型（プロファイル）のプロダクトも守る、共通の約束（M20 #237、ADR 0064）。

約束はここが正本。人が読む説明は docs/charter.md、プロダクトには `.baton/charter.md`（render_charter）を置く。
どの約束にも、確かめ方を決める。文章だけの約束は置かない（合否はプログラムが決める）。

確かめ方は 3 つ：
- buildia：Buildia の関門（テストが先に落ちる・形の検査・約束の検査のワークフロー）が確かめる。型は何も書かない
- command：型が、プロダクトで動かすコマンド（lint・テストなど）を決める
- not_applicable：その型には当てはまらない（例：画面の無い型の a11y）。型が理由を書く
"""

from dataclasses import dataclass
from typing import Literal

CHARTER_FILE = ".baton/charter.md"

Check = Literal["buildia", "command"]


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    body: str
    check: Check  # 既定の確かめ方。command の約束は、型ごとにコマンドを決める
    ui_only: bool = False  # 画面のある型だけ。画面の無い型は not_applicable にしてよい
    api_only: bool = False  # 外に約束（API・道具）を出す型だけ


RULES: tuple[Rule, ...] = (
    Rule(
        "C1",
        "約束が先",
        "サーバーと客は、約束だけでつながる。HTTP は OpenAPI 3.1（`api/openapi.json`）、MCP は道具の JSON Schema が"
        "正本。客の型は約束から作り、手で写さない。約束を壊す変更は、版を上げるときだけ",
        "command",
        api_only=True,
    ),
    Rule(
        "C2",
        "層と依存の向き",
        "層を分け、依存の向きを 1 つに決める（画面 → 客 → 約束 ← サーバー ← 領域）。領域のコードは外の世界"
        "（HTTP・DB・ファイル・時計）を知らない。向きは道具で検査する",
        "command",
    ),
    Rule(
        "C3",
        "命名",
        "領域の言葉は用語集（`docs/glossary.md`）の言葉を使う。書き方（大文字・小文字・区切り）は言語の慣習に"
        "合わせ、lint で揃える。略語は用語集にあるものだけ",
        "command",
    ),
    Rule(
        "C4",
        "失敗の返し方",
        "HTTP の失敗は Problem Details（RFC 9457、`application/problem+json`）で返し、呼ぶ側が分けるための "
        "`code` を持つ。MCP の道具の失敗は `isError` と、人が読める理由。握りつぶさない",
        "buildia",
        api_only=True,
    ),
    Rule(
        "C5",
        "設定と秘密",
        "設定は環境変数で読む（12-Factor）。秘密（トークン・パスワード・鍵）はリポジトリに置かず、記録にも"
        "出さない。既定の値は手元で動くもの",
        "command",
    ),
    Rule(
        "C6",
        "観測",
        "OpenTelemetry の約束（`service.name` などの印・根のスパン・評価の出来事）に従う。"
        "`OTEL_EXPORTER_OTLP_ENDPOINT` が無ければ何も送らない",
        "buildia",
    ),
    Rule(
        "C7",
        "画面の使いやすさ",
        "WCAG 2.2 AA。キーボードで全部使える、色だけで伝えない、明暗の両方、狭い幅でも崩れない。自動の検査"
        "（axe など）を E2E に入れる",
        "command",
        ui_only=True,
    ),
    Rule(
        "C8",
        "テストが先",
        "完了の条件をテストにし、実装の前に落ちることを確かめる。単体と E2E の両方を持つ",
        "buildia",
    ),
    Rule(
        "C9",
        "書式・lint・型",
        "書式・lint・型の検査を、手元と CI で同じ道具・同じ設定で動かす。警告を残さない",
        "command",
    ),
    Rule(
        "C10",
        "依存の版",
        "依存は版を固定する（ロックファイル）。actions とイメージも版かダイジェストで固定する。"
        "更新は Dependabot の PR で",
        "command",
    ),
)

RULE_IDS: tuple[str, ...] = tuple(r.id for r in RULES)


def rule(rule_id: str) -> Rule:
    return next(r for r in RULES if r.id == rule_id)


def render_charter() -> str:
    """プロダクトに置く `.baton/charter.md`。どの役もこれを読んで守る。"""
    lines = [
        "# 憲章（共通の約束）",
        "",
        "Buildia が作るどのプロダクトも守る約束。確かめ方は `.baton/profile/profile.json` の `charter` にある。",
        "このファイルは Buildia が置く。書き換えない。",
        "",
    ]
    for r in RULES:
        lines += [f"## {r.id} {r.title}", "", r.body, ""]
    return "\n".join(lines)
