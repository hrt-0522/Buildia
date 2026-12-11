"""API の壊す変更の例外の表（api/breaking-changes.json、docs/api.md#rules）。

oasdiff が見つけた壊す変更（level 3 = ERR）は、表に「この PR で壊すと決めた」行があるものだけ通す。
行は規則・方法・パス・理由・PR 番号を持ち、その PR の中でだけ効く（後の PR で同じ変更をもう一度壊しても通さない）。
"""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from application_creator.core.api_changes import AcceptedBreaks, unaccepted

ROOT = Path(__file__).resolve().parents[2]


def change(
    rule: str = "api-security-anonymous-access-removed", method: str = "POST", path: str = "/api/v1/x"
) -> dict[str, Any]:
    return {"id": rule, "level": 3, "operation": method, "path": path, "text": "…"}


def table(*rows: dict[str, Any]) -> AcceptedBreaks:
    return AcceptedBreaks.model_validate({"accepted": list(rows)})


ROW = {
    "id": "api-security-anonymous-access-removed",
    "method": "POST",
    "path": "/api/v1/x",
    "reason": "鍵を必須にする（#115）",
    "pr": 149,
}


def test_a_break_without_a_row_fails() -> None:
    assert unaccepted([change()], table(), pr=149) == [change()]


def test_a_break_with_its_row_in_the_same_pr_passes() -> None:
    assert unaccepted([change()], table(ROW), pr=149) == []


def test_a_row_only_counts_in_its_own_pr() -> None:
    assert unaccepted([change()], table(ROW), pr=150) == [change()]
    assert unaccepted([change()], table(ROW), pr=None) == [change()]  # 手元（PR でない）では例外は効かない


def test_a_row_matches_rule_method_and_path_exactly() -> None:
    assert unaccepted([change(rule="api-path-removed-without-deprecation")], table(ROW), pr=149) != []
    assert unaccepted([change(method="GET")], table(ROW), pr=149) != []
    assert unaccepted([change(path="/api/v1/y")], table(ROW), pr=149) != []
    assert unaccepted([change(path="/api/v1/x/{id}")], table(ROW), pr=149) != []  # 前方一致や * は無い


def test_warnings_and_info_are_not_counted() -> None:
    assert unaccepted([{**change(), "level": 2}, {**change(), "level": 1}], table(), pr=149) == []


@pytest.mark.parametrize(
    "bad",
    [
        {**ROW, "reason": ""},
        {**ROW, "reason": "   "},
        {**ROW, "pr": 0},
        {**ROW, "path": "*"},
        {**ROW, "path": "/api/v1/*"},
        {**ROW, "method": "post"},
        {**ROW, "id": ""},
        {**ROW, "extra": 1},
    ],
)
def test_a_row_needs_a_reason_a_pr_and_an_exact_operation(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        table(bad)


def test_the_table_in_the_repository_is_valid() -> None:
    AcceptedBreaks.model_validate_json((ROOT / "api" / "breaking-changes.json").read_text(encoding="utf-8"))
