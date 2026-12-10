"""文書の表（#112）：どのアプリにも同じ 32 本の標準の文書の一覧を持ち込む。

型は Textbook Creator の docs/README.md と同じ。arc42 の 12 節に、品質（ISO/IEC 25010）・要件
（ISO/IEC/IEEE 29148）・運用と守りの文書・観測と評価とデータの設計を足したもの。
どの行の「場所」にも、次のどれかを必ず書く（書き忘れと「要らないと決めたもの」を区別するため）。

- ある：文書へのリンク（`[名前](相対パス#見出し)`）。リンク先のファイルがあること（https のリンクは確かめない）
- まだ：`まだ：#Issue の番号`。足りない部分がある文書は、リンクと「まだ」を両方書く
- 要らない：`要らない：理由`
"""

import re
from dataclasses import dataclass
from pathlib import Path

HEADER = "| 区分 | 文書 | 書くこと | 型 | 場所 |"
LINK = re.compile(r"\[[^\]]+\]\(([^)\s]+)\)")
LATER = re.compile(r"まだ：#\d+")
NOT_NEEDED = re.compile(r"要らない：(.*)")


@dataclass(frozen=True)
class CatalogDoc:
    section: str
    name: str
    key: str
    what: str
    standard: str


def _docs(section: str, *rows: tuple[str, str, str, str]) -> list[CatalogDoc]:
    return [CatalogDoc(section, name, key, what, standard) for name, key, what, standard in rows]


CATALOG: tuple[CatalogDoc, ...] = tuple(
    _docs(
        "製品と要件",
        ("製品の目的", "vision", "何を作り、何をやらないか", "arc42 1 節"),
        ("利用者と関係者", "stakeholders", "誰が、どんな場面で使い、何を期待するか", "arc42 1 節・29148"),
        ("機能の要件", "requirements", "できることの全部。番号を付け、API の操作と対応させる", "29148"),
        ("品質の要件", "quality", "品質特性ごとの目標と、確かめ方の場面", "arc42 10 節・ISO/IEC 25010"),
        ("制約", "constraints", "規約・お金・動く環境・外のサービスなど、選べないこと", "arc42 2 節"),
        ("ロードマップ", "roadmap", "時点の見通し", "―"),
    )
    + _docs(
        "アーキテクチャ",
        ("文脈と範囲", "context", "外とのつながり", "arc42 3 節"),
        ("解決の方針", "solution-strategy", "全体の考え方を 1 枚で", "arc42 4 節"),
        ("構成要素", "building-blocks", "層・モジュールと、層をまたぐ約束", "arc42 5 節"),
        ("実行時の振る舞い", "runtime", "主な場面での動き", "arc42 6 節"),
        ("配置", "deployment", "どこで何が動くか", "arc42 7 節"),
        ("横断の考え方", "crosscutting", "秘密・閉じ込め・誤りの扱い・止めない・記録など", "arc42 8 節"),
        ("決定の記録", "decisions", "なぜそう決めたかと、どう変わってきたか", "arc42 9 節"),
        ("リスクと技術的負債", "risks", "分かっている問題と借り。行ごとに Issue か受け入れる理由", "arc42 11 節"),
        ("用語集", "glossary", "そのアプリの言葉", "arc42 12 節"),
    )
    + _docs(
        "詳細設計",
        ("データの形", "data", "保存するものの形・バージョン・残す期間", "―"),
        ("API", "api", "資源と操作、誤りの形", "OpenAPI"),
        ("入口ごと", "clients", "画面・CLI・MCP など入口ごとの設計", "―"),
        ("画面", "screens", "画面と操作", "―"),
        ("観測の設計", "observability", "トレース・メトリクス・ログの出し方と置き場", "OpenTelemetry"),
        ("評価の設計", "evaluation", "ループの中の関門と、外からの採点", "―"),
        ("セキュリティ", "security", "守るもの・入口・脅威・手当て・残るリスク", "脅威モデル"),
    )
    + _docs(
        "品質の確かめ",
        ("テストの方針", "testing", "テストの種類の使い分けと、CI で回すもの", "―"),
    )
    + _docs(
        "運用",
        ("運用の手順", "runbook", "起動・更新・止まったときの対応", "手順書"),
        ("監視の目標", "slo", "何を見て、どうなったら知らせるか", "SLO"),
        ("障害の振り返り", "postmortems", "起きたこと・原因・直したこと", "ポストモーテム"),
        ("リリースとバージョン", "releases", "バージョンの付け方と変更の記録", "―"),
    )
    + _docs(
        "利用者向け",
        ("使い方", "manual", "利用者向けの手引き", "―"),
        ("README", "readme", "入れ方・動かし方", "―"),
    )
    + _docs(
        "開発",
        ("開発の決まり", "contributing", "Issue・ブランチ・コミット・PR", "―"),
        ("文書の決まり", "doc-rules", "鮮度の分け方と、この表", "―"),
        ("依存とライセンス", "dependencies", "使っている部品とライセンス", "―"),
    )
)


def _rows(text: str) -> list[list[str]] | None:
    """HEADER の表の行（ヘッダーと区切りを除く）。セルは前後の空白を落とす。表がなければ None。"""
    lines = text.splitlines()
    if HEADER not in lines:
        return None
    rows = []
    for line in lines[lines.index(HEADER) + 2 :]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows


def _cell_problems(base: Path, name: str, cell: str) -> list[str]:
    links = LINK.findall(cell)
    local = [t for t in links if not t.startswith(("https://", "http://"))]
    missing = [t for t in local if not (base / t.split("#", 1)[0]).exists()]
    problems = [f"{name}：リンク先 {t} が無い" for t in missing]
    reason = NOT_NEEDED.search(cell)
    if reason and not reason.group(1).strip():
        problems.append(f"{name}：要らないなら理由を書く（要らない：理由）")
    if not (links or LATER.search(cell) or reason):
        problems.append(f"{name}：場所は「リンク」「まだ：#番号」「要らない：理由」のどれか（今は「{cell}」）")
    return problems


def catalog_cells(path: Path) -> dict[str, str]:
    """表の「文書」から「場所」のセルへ。表が無ければ空。"""
    rows = _rows(path.read_text(encoding="utf-8")) if path.exists() else None
    return {row[1]: row[4] if len(row) > 4 else "" for row in rows or [] if len(row) > 1}


def validate_catalog(path: Path) -> list[str]:
    """文書の表の md を確かめ、問題の一覧を返す。リンクは表のファイルからの相対パスで探す。"""
    if not path.exists():
        return [f"{path.name} が無い。32 本の文書の表を置く"]
    rows = _rows(path.read_text(encoding="utf-8"))
    if rows is None:
        return [f"{path.name} に文書の表（{HEADER}）が無い"]
    known = {d.name for d in CATALOG}
    seen = catalog_cells(path)
    problems = [f"{name}：表の文書の一覧に無い" for name in seen if name not in known]
    for doc in CATALOG:
        if doc.name not in seen:
            problems.append(f"{doc.name}：行が無い（{doc.section}）")
        else:
            problems += _cell_problems(path.parent, doc.name, seen[doc.name])
    return problems
