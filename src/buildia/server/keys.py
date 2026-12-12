"""入口ごとの鍵（docs/api.md#keys）と、操作の記録（docs/api.md#audit）。

鍵は入口（screen・cli・mcp）ごとに出す。サーバーは鍵の SHA-256 だけを <root>/keys.json に持ち、鍵そのものは
作ったときに一度だけ見せる。書き換える操作は <root>/audit.jsonl に 1 行ずつ足す（消さない）。
"""

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

Scope = Literal["read", "operate", "admin"]
Entry = Literal["screen", "cli", "mcp"]
SCOPES: tuple[Scope, ...] = ("read", "operate", "admin")
PREFIX = "ac_"
TOUCH_EVERY_S = 60.0  # 最後に使った時刻を書き直す間隔（読むたびに書かない）


class Key(BaseModel):
    """鍵 1 つ（keys.json の 1 行）。鍵そのものは持たない。"""

    key_id: str
    name: str
    entry: Entry
    scopes: list[Scope]
    sha256: str
    created_at: float
    last_used_at: float | None = None
    revoked_at: float | None = None

    def allows(self, scope: Scope) -> bool:
        return self.revoked_at is None and scope in self.scopes


class KeyFile(BaseModel):
    keys: list[Key] = Field(default_factory=list)


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


class KeyStore:
    """<root>/keys.json を読み書きする。ファイルは 0600。"""

    def __init__(self, root: Path) -> None:
        self.path = root / "keys.json"
        self._lock = threading.Lock()

    def _read(self) -> KeyFile:
        if not self.path.exists():
            return KeyFile()
        return KeyFile.model_validate_json(self.path.read_text(encoding="utf-8"))

    def _write(self, data: KeyFile) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data.model_dump_json(indent=2) + "\n")
        os.replace(tmp, self.path)

    def listed(self) -> list[Key]:
        return self._read().keys

    def create(self, name: str, entry: Entry, scopes: list[Scope], now: float | None = None) -> tuple[str, Key]:
        """鍵を作る。返す鍵そのものは、ここでしか見られない。"""
        secret = PREFIX + secrets.token_urlsafe(32)
        key = Key(
            key_id=secrets.token_hex(4),
            name=name,
            entry=entry,
            scopes=sorted(set(scopes), key=SCOPES.index),
            sha256=digest(secret),
            created_at=time.time() if now is None else now,
        )
        with self._lock:
            data = self._read()
            data.keys.append(key)
            self._write(data)
        return secret, key

    def revoke(self, key_id: str, now: float | None = None) -> bool:
        with self._lock:
            data = self._read()
            found = False
            for k in data.keys:
                if k.key_id == key_id and k.revoked_at is None:
                    k.revoked_at = time.time() if now is None else now
                    found = True
            if found:
                self._write(data)
        return found

    def verify(self, secret: str | None, now: float | None = None) -> Key | None:
        """鍵が合えば、その鍵（取り消したものも返す。範囲は allows で見る）。合わなければ None。"""
        if not secret or not secret.startswith(PREFIX):
            return None
        wanted = digest(secret)
        now = time.time() if now is None else now
        with self._lock:
            data = self._read()
            found = next((k for k in data.keys if hmac.compare_digest(k.sha256, wanted)), None)
            if found is not None and (found.last_used_at is None or now - found.last_used_at >= TOUCH_EVERY_S):
                found.last_used_at = now
                self._write(data)
        return found


def audit(root: Path, row: dict[str, object]) -> None:
    """書き換える操作 1 つを <root>/audit.jsonl に足す。鍵そのものは書かない。"""
    path = root / "audit.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
