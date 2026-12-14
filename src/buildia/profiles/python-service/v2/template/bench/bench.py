"""ベンチマーク：/health を何度も呼び、1 回あたりの時間が基準の 2 倍を超えたら 1 で終わる。

基準は bench/baseline.json（CI の機械は速さがぶれるので、ゆとりを 2 倍にしている）。
"""

import json
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider

from app.api import create_app

BASELINE = Path(__file__).resolve().parent / "baseline.json"
ROUNDS = 200


def measure() -> float:
    client = TestClient(create_app(TracerProvider()))
    started = time.perf_counter()
    for _ in range(ROUNDS):
        client.get("/health")
    return (time.perf_counter() - started) / ROUNDS * 1000


def main() -> int:
    took = measure()
    limit = json.loads(BASELINE.read_text(encoding="utf-8"))["health_ms"] * 2
    print(f"/health {took:.2f}ms（上限 {limit:.2f}ms）")
    return 0 if took <= limit else 1


if __name__ == "__main__":
    sys.exit(main())
