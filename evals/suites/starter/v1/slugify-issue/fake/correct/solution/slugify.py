"""題を URL に使える形（スラッグ）にする。"""

import re


def slugify(title: str) -> str:
    """小文字にし、英数字（ASCII）以外の続きを - 1 つにする。前後の - は付けない。"""
    out = "".join(ch if ch.isascii() and ch.isalnum() else "-" for ch in title.lower())
    return re.sub(r"-+", "-", out).strip("-")
