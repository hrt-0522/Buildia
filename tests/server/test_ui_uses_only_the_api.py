"""画面は API（/api/v1）だけを呼ぶ（#174、docs/api.md）。画面だけの裏道を作らない。

- 画面が呼べる道は、OpenAPI から作った型（ui/src/lib/schema.ts の RootRoute・ProductRoute）だけ。
  無い道を書くと、画面の型の検査（npm run typecheck）で落ちる
- fetch と EventSource を呼んでよいのは ui/src/lib/api.ts だけ（ほかの画面は、そこを通る）
"""

import re
from pathlib import Path

import build_openapi

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "ui" / "src"
CALLS = re.compile(r"\b(fetch|EventSource|XMLHttpRequest)\s*\(")


def test_the_route_types_list_every_path_of_the_api() -> None:
    outside, inside = build_openapi.routes(build_openapi.spec())
    text = (UI / "lib" / "schema.ts").read_text(encoding="utf-8")
    assert len(outside) == len(build_openapi.spec()["paths"])
    for path in outside:
        assert build_openapi.ts_route(path) in text
    assert "/settings" in inside
    assert "export type RootRoute = " in text
    assert "export type ProductRoute = " in text


def test_the_screen_builds_api_paths_only_from_the_route_types() -> None:
    base = (UI / "lib" / "base.ts").read_text(encoding="utf-8")
    assert "export function api(path: ProductPath)" in base
    assert "export function rootApi(path: RootPath)" in base
    assert "export type ProductPath = ProductRoute |" in base
    assert "export type RootPath = RootRoute |" in base


def test_only_the_api_module_talks_to_the_server() -> None:
    offenders = []
    for path in UI.rglob("*.ts*"):
        if path.name.endswith((".test.ts", ".test.tsx")) or path == UI / "lib" / "api.ts":
            continue
        if CALLS.search(path.read_text(encoding="utf-8")):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []
