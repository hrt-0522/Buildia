"""要求定義の対話の受け口：サーバーが置き、ランナーが拾う（home/inbox/interviews/）。"""

import os
import time
from pathlib import Path

from pydantic import ValidationError

from application_creator.core.interview import InboxItem


def _folder(home: Path) -> Path:
    return home / "inbox" / "interviews"


def post(home: Path, item: InboxItem) -> Path:
    """置く。書きかけを拾われないように、別の名前で書いてから名前を変える。並びは置いた順。"""
    folder = _folder(home)
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{time.time_ns():020d}-{item.interview_id}.json"
    tmp = folder / f".{name}.tmp"
    tmp.write_text(item.model_dump_json(), encoding="utf-8")
    os.replace(tmp, folder / name)
    return folder / name


def pending(home: Path) -> list[InboxItem]:
    """まだ拾われていないもの（消さない）。画面が、拾われる前の発言を出すため。"""
    folder = _folder(home)
    items = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            items.append(InboxItem.model_validate_json(path.read_text(encoding="utf-8")))
        except (ValidationError, OSError):
            continue
    return items


def take(home: Path) -> list[InboxItem]:
    """置かれた順に拾って消す。形の合わないものは bad/ に移す。"""
    folder = _folder(home)
    if not folder.is_dir():
        return []
    items = []
    for path in sorted(folder.glob("*.json")):
        try:
            items.append(InboxItem.model_validate_json(path.read_text(encoding="utf-8")))
        except (ValidationError, OSError):
            bad = folder / "bad"
            bad.mkdir(exist_ok=True)
            path.replace(bad / path.name)
            continue
        path.unlink()
    return items
