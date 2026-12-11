"""題を URL に使える形（スラッグ）にする。"""


def slugify(title: str) -> str:
    """小文字にし、英数字（ASCII）以外を - にする。前後の - は付けない。"""
    out = [ch if ch.isascii() and ch.isalnum() else "-" for ch in title.lower()]
    return "".join(out).replace("--", "-").strip("-")
