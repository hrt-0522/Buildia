"""ファビコンの PNG と ICO を、正本の ui/public/favicon.svg から作る（#184、ADR 0105）。

  uv run python tools/build_favicon.py

- favicon.ico：16・32・48 の PNG を入れた ICO（古いブラウザとブックマーク）
- apple-touch-icon.png：180 の PNG（ホーム画面。角は端末が丸めるので、四角いまま塗る）

明るい色で描く（ICO と PNG は色の好みを読めない）。描くのは Playwright の Chromium。
別の版の Chromium しか無いときは APPLICATION_CREATOR_CHROMIUM にその場所を入れる。
"""

import os
import re
import struct
from pathlib import Path

from playwright.sync_api import sync_playwright

PUBLIC = Path(__file__).resolve().parents[1] / "ui" / "public"
SVG = PUBLIC / "favicon.svg"
ICO_SIZES = (16, 32, 48)
TOUCH = 180


def light(svg: str) -> str:
    """色の好みの切り替え（@media）を外し、明るい色だけにする。"""
    return re.sub(r"@media \(prefers-color-scheme: dark\) \{.*?\}\s*\}", "", svg, flags=re.S)


def touch(svg: str) -> str:
    """角を丸めない（端末が丸める）。"""
    return svg.replace('rx="7"', 'rx="0"')


def ico(pngs: list[bytes]) -> bytes:
    """PNG を入れた ICO を作る（Windows Vista から読める形）。"""
    head = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries = b""
    for size, data in zip(ICO_SIZES, pngs, strict=True):
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return head + entries + b"".join(pngs)


def render(svg: str, sizes: list[int]) -> list[bytes]:
    out = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("APPLICATION_CREATOR_CHROMIUM") or None)
        for size in sizes:
            page = browser.new_page(viewport={"width": size, "height": size}, device_scale_factor=1)
            body = svg.replace("<svg ", f'<svg width="{size}" height="{size}" ', 1)
            page.set_content(f'<html><body style="margin:0;background:transparent">{body}</body></html>')
            out.append(page.screenshot(omit_background=True, clip={"x": 0, "y": 0, "width": size, "height": size}))
            page.close()
        browser.close()
    return out


def main() -> None:
    svg = light(SVG.read_text(encoding="utf-8"))
    (PUBLIC / "favicon.ico").write_bytes(ico(render(svg, list(ICO_SIZES))))
    (PUBLIC / "apple-touch-icon.png").write_bytes(render(touch(svg), [TOUCH])[0])
    print("ui/public/favicon.ico と apple-touch-icon.png を作った")


if __name__ == "__main__":
    main()
