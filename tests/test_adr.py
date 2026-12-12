"""設計判断の記録（ADR、#179）：どの ADR も形がそろい、一覧に載っている。"""

import re
from pathlib import Path

import pytest
import yaml

ADR = Path(__file__).resolve().parent.parent / "docs" / "adr"
NAME = re.compile(r"^(\d{4})-[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
HEADINGS = ["背景", "決めたこと", "選ばなかったもの", "理由", "影響"]
STATUSES = {"proposed", "accepted", "superseded"}
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _records() -> list[Path]:
    return sorted(p for p in ADR.glob("*.md") if p.name != "README.md")


def _front(text: str) -> dict[str, object]:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, "front matter がない"
    data = yaml.safe_load(m.group(1))
    assert isinstance(data, dict)
    return data


def test_there_are_records() -> None:
    assert len(_records()) >= 11, "基本設計書の D1〜D11 の分だけは要る"


@pytest.mark.parametrize("path", _records(), ids=lambda p: p.name)
def test_each_record_has_the_shape(path: Path) -> None:
    m = NAME.match(path.name)
    assert m, f"{path.name}：名前は NNNN-<短い英小文字の名前>.md"
    number = int(m.group(1))
    assert number < 100, "0100 から先は画面・CLI・MCP の作業が使う。ここは 0001〜0099"
    text = path.read_text(encoding="utf-8")
    fm = _front(text)
    assert str(fm.get("title", "")).startswith(f"ADR {m.group(1)}："), "title は「ADR NNNN：題」"
    assert fm.get("status") in STATUSES
    assert DATE.match(str(fm.get("date", ""))), "date は決めた日（YYYY-MM-DD）"
    if fm["status"] == "superseded":
        assert re.fullmatch(r"\d{4}", str(fm.get("superseded_by", ""))), "superseded なら superseded_by に番号"
    heads = re.findall(r"^## (.+)$", text, re.M)
    assert heads == HEADINGS, f"{path.name}：見出しは {HEADINGS} をこの順で"
    for h in HEADINGS:
        body = text.split(f"## {h}\n", 1)[1].split("\n## ", 1)[0]
        assert body.strip(), f"{path.name}：{h} が空"


def test_numbers_are_consecutive_and_unique() -> None:
    numbers = [int(NAME.match(p.name).group(1)) for p in _records() if NAME.match(p.name)]  # type: ignore[union-attr]
    small = sorted(n for n in numbers if n < 100)
    assert small == list(range(1, len(small) + 1)), "0001 から続き番号で、重ならない"


def test_index_lists_every_record_with_its_status() -> None:
    index = (ADR / "README.md").read_text(encoding="utf-8")
    for path in _records():
        fm = _front(path.read_text(encoding="utf-8"))
        rows = [line for line in index.splitlines() if line.startswith("|") and f"]({path.name})" in line]
        row = rows[0] if rows else None
        assert row, f"README.md の一覧に {path.name} が無い"
        assert f"| {fm['status']} |" in row, f"{path.name}：一覧の状態が {fm['status']} と合わない"


def test_superseded_points_to_an_existing_record() -> None:
    names = {p.name[:4] for p in _records()}
    for path in _records():
        fm = _front(path.read_text(encoding="utf-8"))
        if fm["status"] == "superseded":
            assert str(fm["superseded_by"]) in names
