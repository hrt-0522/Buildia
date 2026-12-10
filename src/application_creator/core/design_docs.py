"""設計書の枠組み（#96）：どのプロダクトでも同じ 12 種類の設計書を、同じ見出しで持つ。

形（種類・見出し・前置き）はここで決め、プログラムが検査する。中身の深さは役に任せる
（「未定」と書いてよい。当てはまらない種類は、対象外にできるものだけ、理由を書いて対象外にする）。
1 種類に 1 つのスキル（`application_creator/skills/<key>/`：SKILL.md とひな形 template.md）がある。

12 種類は、32 本の標準の文書の表（core/doc_catalog.py）の一部にあたる（#112）。プロダクトは
`docs/documents.md` に表を持ち、設計書が受け持つ行には設計書へのリンクを書く（COVERED_BY）。
残りの行は「まだ：#Issue」か「要らない：理由」。表のひな形はスキル documents にある。
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from application_creator.core.doc_catalog import CATALOG, HEADER, catalog_cells, validate_catalog

DESIGN_DIR = "docs/design"
ADR_DIR = f"{DESIGN_DIR}/adr"
CHANGES = "変更の記録"
STATUSES = ("draft", "not_applicable")
ADR_STATUSES = ("proposed", "accepted", "superseded")


@dataclass(frozen=True)
class DesignDoc:
    number: int
    key: str
    title: str
    headings: tuple[str, ...]
    may_skip: bool = False
    per: Literal["product", "task", "decision"] = "product"

    @property
    def path(self) -> str:
        """プロダクトに 1 組の設計書の置き場所。タスクごとのものは task_design_path、ADR は ADR_DIR。"""
        return f"{DESIGN_DIR}/{self.number:02d}-{self.key}.md"


DESIGN_DOCS: tuple[DesignDoc, ...] = (
    DesignDoc(
        1,
        "basic-design",
        "基本設計書",
        ("全体の構成", "言語・フレームワーク・道具", "フォルダの構成", "モジュールの分け方", "非機能の目標", CHANGES),
    ),
    DesignDoc(2, "screens", "画面設計書", ("画面の一覧", "画面の遷移", "画面ごとの項目と操作", CHANGES), may_skip=True),
    DesignDoc(
        3,
        "api",
        "API 設計書",
        ("API の一覧", "認証", "エラーコード", "非同期のメッセージ・イベント", CHANGES),
        may_skip=True,
    ),
    DesignDoc(
        4,
        "data-model",
        "データモデル設計書",
        ("ER 図", "項目の辞書", "状態遷移", "データの寿命と移行", CHANGES),
        may_skip=True,
    ),
    DesignDoc(5, "class-diagram", "クラス図", ("クラス図", "クラスごとの役目", CHANGES)),
    DesignDoc(6, "sequence", "シーケンス図", ("使い方の一覧", "シーケンス図", CHANGES)),
    DesignDoc(
        7,
        "infrastructure",
        "インフラ・配置設計書",
        ("論理構成", "スケーリング", "環境", "設定と環境変数", "秘密の置き場所", "載せ先ごとの対応表", CHANGES),
        may_skip=True,
    ),
    DesignDoc(8, "test-design", "テスト設計書", ("テストの段と道具", "E2E のシナリオ", "要件とテストの対応", CHANGES)),
    DesignDoc(
        9,
        "operations",
        "運用・監視設計書",
        ("ログ", "メトリクスとアラーム", "改善項目につなぐシグナル", "ロールバック", CHANGES),
    ),
    DesignDoc(
        10,
        "detailed-design",
        "詳細設計書",
        ("目的", "変えるファイル", "クラス図", "シーケンス図", "形", "受け入れ条件", "テストの観点"),
        per="task",
    ),
    DesignDoc(
        11,
        "security",
        "セキュリティ設計書",
        ("守るもの", "脅威と対策", "認証と認可", "権限", "個人情報の扱い", "依存の脆弱性", CHANGES),
    ),
    DesignDoc(
        12, "adr", "設計判断の記録（ADR）", ("背景", "決めたこと", "選ばなかったもの", "理由", "影響"), per="decision"
    ),
)


PRODUCT_DOCUMENTS = "docs/documents.md"
# 表を探す場所。新しいプロダクトは docs/documents.md。取り込んだリポジトリには、Textbook Creator（型の元）の
# ように docs/README.md に表を持つものもある。どちらも同じ表（doc_catalog.HEADER）として読む（M16）
DOCUMENT_TABLES = (PRODUCT_DOCUMENTS, "docs/README.md")

# 32 本の表の行（doc_catalog の key）→ その行を受け持つ設計書（DESIGN_DOCS の key）。
# 詳細設計書はタスクごとなので、表には載せない（設計書の一覧の中で扱う）。
COVERED_BY: dict[str, tuple[str, ...]] = {
    "quality": ("basic-design",),
    "context": ("basic-design",),
    "solution-strategy": ("basic-design",),
    "building-blocks": ("basic-design", "class-diagram"),
    "runtime": ("sequence",),
    "deployment": ("infrastructure",),
    "decisions": ("adr",),
    "data": ("data-model",),
    "api": ("api",),
    "screens": ("screens",),
    "observability": ("operations",),
    "security": ("security",),
    "testing": ("test-design",),
    "runbook": ("operations",),
    "slo": ("operations",),
}


def by_key(key: str) -> DesignDoc:
    return next(d for d in DESIGN_DOCS if d.key == key)


def task_design_path(task_id: str) -> str:
    return f"{DESIGN_DIR}/tasks/{task_id}/10-detailed-design.md"


_FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)


def parse_front_matter(text: str) -> dict[str, str]:
    """先頭の `---` で囲んだ前置きを、`名前: 値` の組にする（1 行に 1 つ。入れ子は使わない）。"""
    match = _FRONT.match(text)
    if not match:
        return {}
    pairs = (line.split(":", 1) for line in match.group(1).splitlines() if ":" in line)
    return {k.strip(): v.strip() for k, v in pairs}


def headings_of(text: str) -> list[str]:
    """`## ` の見出しを、上から順に。コードブロックの中は数えない。"""
    found, fenced = [], False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("## "):
            found.append(line[3:].strip())
    return found


def _front_problems(doc: DesignDoc, rel: str, meta: dict[str, str]) -> list[str]:
    """前置きの問題。"""
    if meta.get("doc") != doc.key:
        return [f"{rel}：前置きの doc が {doc.key} でない"]
    status = meta.get("status", "")
    allowed = ADR_STATUSES if doc.per == "decision" else STATUSES
    if status not in allowed:
        return [f"{rel}：前置きの status は {' / '.join(allowed)} のどれか（今は「{status}」）"]
    if status == "not_applicable" and not doc.may_skip:
        return [f"{rel}：{doc.title}は対象外にできない"]
    if status == "not_applicable" and not meta.get("reason"):
        return [f"{rel}：対象外なら、前置きの reason に理由を書く"]
    return []


def _heading_problems(doc: DesignDoc, rel: str, text: str) -> list[str]:
    """ひな形の見出しが、すべて、同じ順にあるか。"""
    have = headings_of(text)
    missing = [f"{rel}：見出し「{h}」が無い" for h in doc.headings if h not in have]
    if missing:
        return missing
    if [h for h in have if h in doc.headings] != list(doc.headings):
        return [f"{rel}：見出しの順が違う。{' → '.join(doc.headings)} の順に書く"]
    return []


def _check(doc: DesignDoc, root: Path, rel: str) -> list[str]:
    path = root / rel
    if not path.exists():
        return [f"{rel} が無い。{doc.title}のスキル（{doc.key}）のひな形から書く"]
    text = path.read_text(encoding="utf-8")
    meta = parse_front_matter(text)
    problems = _front_problems(doc, rel, meta)
    if problems or meta.get("status") == "not_applicable":
        return problems
    return _heading_problems(doc, rel, text)


def _link_target(doc: DesignDoc) -> str:
    """表（docs/documents.md）から設計書へのリンク先。ADR はフォルダ。"""
    rel = f"{ADR_DIR}/" if doc.per == "decision" else doc.path
    return rel.removeprefix("docs/")


def documents_table(root: Path) -> Path | None:
    """文書の表のファイル（DOCUMENT_TABLES の順に、表の見出しの行があるもの）。無ければ None。"""
    for rel in DOCUMENT_TABLES:
        path = root / rel
        if path.is_file() and HEADER in path.read_text(encoding="utf-8").splitlines():
            return path
    return None


def validate_documents(root: Path) -> list[str]:
    """プロダクトの文書の表（32 本の標準の型）：32 行がそろい、どの行の場所も「リンク・まだ・要らない」のどれかか。

    どのプロダクトにも同じ検査。取り込んだリポジトリの表（docs/README.md）も、読むだけで確かめる。
    """
    path = documents_table(root)
    if path is None:
        return [f"{PRODUCT_DOCUMENTS} が無い。スキル documents のひな形から書く"]
    rel = path.relative_to(root).as_posix()
    return [f"{rel}：{p}" for p in validate_catalog(path)]


def _coverage(root: Path) -> list[str]:
    """Application Creator の設計書の組を持つプロダクト：設計書が受け持つ行に、その設計書へのリンクがあるか。"""
    path = root / PRODUCT_DOCUMENTS
    if not path.exists():
        found = documents_table(root)
        return [] if found is None else [f"{PRODUCT_DOCUMENTS} が無い。設計書の組は、表を {PRODUCT_DOCUMENTS} に置く"]
    cells = catalog_cells(path)
    problems = []
    for row in CATALOG:
        for key in COVERED_BY.get(row.key, ()):
            target = _link_target(by_key(key))
            if row.name in cells and f"({target}" not in cells[row.name]:
                problems.append(f"{PRODUCT_DOCUMENTS}：{row.name}の行に {target} へのリンクが無い")
    return problems


def validate_design_set(root: Path) -> list[str]:
    """プロダクトに 1 組の設計書（詳細設計書を除く 11 種類）と文書の表がそろい、形が合っているか。"""
    problems: list[str] = validate_documents(root) + _coverage(root)
    for doc in DESIGN_DOCS:
        if doc.per == "product":
            problems += _check(doc, root, doc.path)
        elif doc.per == "decision":
            adrs = sorted((root / ADR_DIR).glob("*.md")) if (root / ADR_DIR).is_dir() else []
            if not adrs:
                problems.append(f"{ADR_DIR}/ に ADR が無い。大きな選択 1 つにつき 1 枚書く（最初の機能で最低 1 枚）")
            for adr in adrs:
                problems += _check(doc, root, adr.relative_to(root).as_posix())
    return problems


def validate_task_design(root: Path, task_id: str) -> list[str]:
    """タスク 1 つの詳細設計書の形。"""
    return _check(by_key("detailed-design"), root, task_design_path(task_id))
