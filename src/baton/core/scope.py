"""差分の範囲の検査（基本設計書 6 節の「差分の側」）。PR を出す前の最後の決め手。"""

from collections.abc import Iterable, Sequence
from fnmatch import fnmatchcase

# どの役にも書かせない場所。worktree の .git はファイルで、書き換えるとランナーの git が別の場所を向く
ALWAYS_PROTECTED = (".git",)


def _inside(path: str, folder: str) -> bool:
    folder = folder.strip("/")
    return path == folder or path.startswith(folder + "/")


def out_of_scope(changed: Iterable[str], writable: Sequence[str], protected: Sequence[str]) -> list[str]:
    """変わったファイルのうち、その役が書いてはいけないもの（並べ替え済み、重複なし）。

    - writable の glob のどれかに合わなければ範囲の外（* はフォルダもまたぐ）
    - 合っても protected か .git の中なら範囲の外
    """
    bad = set()
    for path in changed:
        guarded = (*ALWAYS_PROTECTED, *protected)
        if any(_inside(path, folder) for folder in guarded) or not any(fnmatchcase(path, g) for g in writable):
            bad.add(path)
    return sorted(bad)
