"""ファビコン（#184、ADR 0105）。ログインの前（鍵なし）でも返し、index.html から指す。"""

import struct
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from application_creator.server.app import STATIC, create_root_app

UI = Path(__file__).resolve().parents[2] / "ui"


@pytest.fixture
def anonymous(tmp_path: Path) -> TestClient:
    return TestClient(create_root_app(tmp_path))  # 鍵もクッキーも無い


def png_size(data: bytes) -> tuple[int, int]:
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    return width, height


@pytest.mark.parametrize(
    ("path", "media"),
    [("/favicon.svg", "image/svg+xml"), ("/favicon.ico", "image/x-icon"), ("/apple-touch-icon.png", "image/png")],
)
def test_icons_are_served_without_a_key(anonymous: TestClient, path: str, media: str) -> None:
    res = anonymous.get(path)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith(media)
    assert "max-age" in res.headers["cache-control"]


def test_the_svg_follows_light_and_dark(anonymous: TestClient) -> None:
    svg = anonymous.get("/favicon.svg").text
    assert "prefers-color-scheme: dark" in svg
    assert "<script" not in svg


def test_the_ico_holds_16_32_and_48(anonymous: TestClient) -> None:
    data = anonymous.get("/favicon.ico").content
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind) == (0, 1)
    sizes = []
    for i in range(count):
        _, _, _, _, _, _, length, offset = struct.unpack("<BBBBHHII", data[6 + 16 * i : 22 + 16 * i])
        sizes.append(png_size(data[offset : offset + length]))
    assert sorted(sizes) == [(16, 16), (32, 32), (48, 48)]


def test_the_touch_icon_is_180(anonymous: TestClient) -> None:
    assert png_size(anonymous.get("/apple-touch-icon.png").content) == (180, 180)


def test_index_points_to_the_icons() -> None:
    for html in (UI / "index.html", STATIC / "index.html"):
        text = html.read_text(encoding="utf-8")
        assert '<link rel="icon" href="/favicon.svg" type="image/svg+xml"' in text
        assert '<link rel="icon" href="/favicon.ico" sizes="32x32"' in text
        assert '<link rel="apple-touch-icon" href="/apple-touch-icon.png"' in text
        assert '<meta name="theme-color"' in text


def test_other_root_files_are_still_the_screen(anonymous: TestClient) -> None:
    """決まった名前だけを返す。ほかの道は今までどおり画面（index.html）。"""
    res = anonymous.get("/favicon.png", headers={"accept": "text/html"})
    assert res.status_code != 200 or '<div id="root">' in res.text
