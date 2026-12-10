"""本番の設定は、人が採用したときだけ変わる（M17 の完了の条件、#119）。

本番の設定の差分（<root>/config/active.json）を書くのは adapters.proposals の adopt と rollback だけで、
それを呼ぶのはサーバーの API（人の操作）だけ。ランナーと評価は読むか、案を置くだけ。
"""

import ast
import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "application_creator"
STORE = SRC / "adapters" / "proposals.py"
WRITERS = {"adopt", "rollback"}


def sources() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def test_only_the_proposal_store_names_the_active_config_file() -> None:
    """ファイルの名前（"active.json"）をコードに書くのは案の置き場だけ（説明の文は数えない）。"""
    literal = re.compile(r"[\"']active\.json[\"']|\bACTIVE_FILE\b|\bactive_path\(")
    named = [p for p in sources() if literal.search(p.read_text(encoding="utf-8"))]
    assert named == [STORE]


def test_inside_the_store_only_adopt_and_rollback_write_the_active_config() -> None:
    tree = ast.parse(STORE.read_text(encoding="utf-8"))
    writers = set()
    for fn in (n for n in tree.body if isinstance(n, ast.FunctionDef)):
        for call in (n for n in ast.walk(fn) if isinstance(n, ast.Call)):
            text = ast.unparse(call)
            if text.startswith("_write(active_path(") or text.startswith("active_path(root).unlink("):
                writers.add(fn.name)
    assert writers == WRITERS


def test_only_the_api_calls_adopt_and_rollback() -> None:
    calls = re.compile(r"\b(?:proposals|store)\.(adopt|rollback)\(|import[^\n]*\b(adopt|rollback)\b")
    callers = {
        p.relative_to(SRC).as_posix() for p in sources() if p != STORE and calls.search(p.read_text(encoding="utf-8"))
    }
    assert callers == {"server/config_api.py"}


def test_runner_and_evaluation_do_not_decide() -> None:
    for folder in ("runner", "evaluation"):
        for path in (SRC / folder).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            assert not re.search(r"\b(adopt|rollback|reject)\(", text.replace("adopt_repo(", "")), path
