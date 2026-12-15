"""try_feature の機能の題は要求書の見出しから取る（#261）。

決め打ちの題だと、要件定義役が「機能の名前と要求書の中身が食い違う」と人の確認待ちにしてしまう。
"""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("try_feature", ROOT / "tools" / "try_feature.py")
assert spec is not None
assert spec.loader is not None
try_feature = importlib.util.module_from_spec(spec)
sys.modules["try_feature"] = try_feature
spec.loader.exec_module(try_feature)


def test_the_title_comes_from_the_request_heading(tmp_path: Path) -> None:
    request = tmp_path / "r.md"
    request.write_text("前書き\n\n# 要求書：メモを置いて読む小さな HTTP の API\n\n## 目的\n", encoding="utf-8")
    assert try_feature.title_of(request) == "メモを置いて読む小さな HTTP の API"


def test_a_request_without_a_heading_keeps_the_default(tmp_path: Path) -> None:
    request = tmp_path / "r.md"
    request.write_text("見出しなし\n", encoding="utf-8")
    assert try_feature.title_of(request) == try_feature.TITLE
