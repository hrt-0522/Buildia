"""常駐の画面と API の速さを、Mac で測る（#186）。

受け口から動かす。名前（before・after など）を 1 つ渡す。

  {"kind": "try", "script": "try_speed.py", "args": ["before"]}

画面の URL は runs/M8-try/checks.json の url。置き場所（既定は ~/Private/Tech/Dev/application-creator-home）に、
測るだけの
鍵（read）を作り、終わったら取り消す。画面の HTML・JS・CSS と、画面が最初に読む API、アプリごとの主な API を
3 回ずつ読み、1 回目と、3 回の中の真ん中の時間（ミリ秒）を runs/M8-speed/<名前>.json に残す。
"""

import json
import re
import statistics
import sys
import time
from pathlib import Path

import httpx2 as httpx

from application_creator.server.keys import KeyStore

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M8-speed"
DEFAULT_ROOT = Path.home() / "Private" / "Tech" / "Dev" / "application-creator-home"
TRIES = 3
PER_PRODUCT = [
    "",
    "/overview",
    "/failures?limit=200",
    "/runs?limit=200",
    "/waiting?limit=200",
    "/quality",
    "/evaluation",
]


def fetch(http: httpx.Client, path: str) -> tuple[int, int, float]:
    """(状態, 大きさ, ミリ秒)。"""
    start = time.perf_counter()
    res = http.get(path)
    return res.status_code, len(res.content), (time.perf_counter() - start) * 1000


def measure(http: httpx.Client, path: str) -> dict[str, object]:
    found = [fetch(http, path) for _ in range(TRIES)]
    times = [ms for _, _, ms in found]
    return {
        "status": found[0][0],
        "bytes": found[0][1],
        "first_ms": round(times[0]),
        "median_ms": round(statistics.median(times)),
    }


def main(argv: list[str]) -> int:
    label = argv[0] if argv else "now"
    base = json.loads((ROOT / "runs" / "M8-try" / "checks.json").read_text(encoding="utf-8"))["url"].rstrip("/")
    store = KeyStore(DEFAULT_ROOT)
    secret, key = store.create("速さの測り（try_speed）", "cli", ["read"])
    try:
        results: dict[str, object] = {}
        with (
            httpx.Client(base_url=base, timeout=120) as page,
            httpx.Client(base_url=base + "/api/v1", timeout=120, headers={"Authorization": f"Bearer {secret}"}) as api,
        ):
            index = page.get("/").text
            for path in ["/", *re.findall(r'(?:src|href)="(/assets/[^"]+)"', index)]:
                results[path] = measure(page, path)
            for path in ["/session", "/products?limit=200", "/fleet"]:
                results["/api/v1" + path] = measure(api, path)
            names = [p["name"] for p in api.get("/products?limit=200").json()["items"]]
            for name in names:
                for path in PER_PRODUCT:
                    results[f"/api/v1/products/{name}{path}"] = measure(api, f"/products/{name}{path}")
    finally:
        store.revoke(key.key_id)
    OUT.mkdir(parents=True, exist_ok=True)
    report = {"label": label, "at": time.time(), "url": base, "results": results}
    (OUT / f"{label}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
