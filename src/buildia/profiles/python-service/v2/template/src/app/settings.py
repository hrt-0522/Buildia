"""設定。環境変数（APP_ で始まるもの）から読む。既定の値は手元で動くもの。"""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8000


def load() -> Settings:
    return Settings(host=os.environ.get("APP_HOST", "127.0.0.1"), port=int(os.environ.get("APP_PORT", "8000")))
