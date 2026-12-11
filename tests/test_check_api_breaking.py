"""tools/check_api_breaking.py：oasdiff の出力を例外の表と照らす（docs/api.md#rules）。"""

import json
from pathlib import Path
from typing import Any

import check_api_breaking
import pytest
from pydantic import ValidationError

ANON = {"id": "api-security-anonymous-access-removed", "level": 3, "operation": "GET", "path": "/api/v1/a", "text": "…"}
WARN = {**ANON, "id": "some-warning", "level": 2}


def files(tmp_path: Path, changes: list[dict[str, Any]], rows: list[dict[str, Any]]) -> tuple[Path, Path]:
    c = tmp_path / "changes.json"
    c.write_text(json.dumps(changes), encoding="utf-8")
    t = tmp_path / "table.json"
    t.write_text(json.dumps({"accepted": rows}), encoding="utf-8")
    return c, t


ROW = {"id": ANON["id"], "method": "GET", "path": "/api/v1/a", "reason": "鍵を必須にする", "pr": 7}


def test_no_breaking_change_passes(tmp_path: Path) -> None:
    c, t = files(tmp_path, [WARN], [])
    assert check_api_breaking.main([str(c), "--pr", "7"], t) == 0


def test_an_empty_output_passes(tmp_path: Path) -> None:
    c, t = files(tmp_path, [], [])
    c.write_text("", encoding="utf-8")
    assert check_api_breaking.main([str(c)], t) == 0


def test_an_unlisted_break_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    c, t = files(tmp_path, [ANON], [])
    assert check_api_breaking.main([str(c), "--pr", "7"], t) == 1
    assert "/api/v1/a" in capsys.readouterr().out


def test_a_listed_break_passes_only_in_its_pr(tmp_path: Path) -> None:
    c, t = files(tmp_path, [ANON], [ROW])
    assert check_api_breaking.main([str(c), "--pr", "7"], t) == 0
    assert check_api_breaking.main([str(c), "--pr", "8"], t) == 1
    assert check_api_breaking.main([str(c)], t) == 1


def test_a_row_without_a_reason_breaks_the_check(tmp_path: Path) -> None:
    c, t = files(tmp_path, [ANON], [{**ROW, "reason": ""}])
    with pytest.raises(ValidationError):
        check_api_breaking.main([str(c), "--pr", "7"], t)
