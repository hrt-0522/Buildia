"""M23 の確かめ（#252）：手元の配達先（Colima の Docker と Caddy）に、型のひな形をそのまま配達する。利用枠は使わない。

  uv run python tools/try_delivery.py

最新の python-service の型のひな形を写し、配達のイメージを作って置く。Caddy を通して、鍵なしは 401、
鍵ありで /health が 200、知らない名前は 404 かを確かめ、消したら開けないことを確かめる。
置き場所は試し専用（runs/M23-delivery/root）。常駐の配達とぶつからないよう、Caddy の名前とポートも分ける。

結果はすべて runs/M23-delivery/ に残す（人に画面の出力を写してもらわない）。
  checks.json   合否と、確かめたこと
  error.txt     途中で止まったときの、止まった場所（traceback）
"""

import base64
import json
import shutil
import sys
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

from buildia.adapters.delivery import DockerDelivery
from buildia.core.profiles import PROFILES_DIR, TEMPLATE_DIR, catalog, profile_dir

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M23-delivery"
PRODUCT = "hello"
PORT = 8790  # 常駐の配達（8780）とぶつからないように


def get(host: str, path: str, auth: str | None = None) -> int:
    headers = {"Host": host} | ({"Authorization": auth} if auth else {})
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=5) as response:
            return int(response.status)
    except urllib.error.HTTPError as error:
        return error.code


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "error.txt").unlink(missing_ok=True)
    checks: dict[str, bool] = {}
    result: dict[str, object] = {"checks": checks}
    target = DockerDelivery(OUT / "root", host_port=PORT, caddy_name="buildia-caddy-try", network="buildia-apps-try")
    try:
        profile = next(p for p in catalog() if p.name == "python-service")
        assert profile.deploy is not None, f"{profile.ref} に配達の項目が無い"
        source = OUT / "source"
        shutil.rmtree(source, ignore_errors=True)
        shutil.copytree(profile_dir(PROFILES_DIR, profile.ref) / TEMPLATE_DIR, source)
        started = time.monotonic()
        delivered = target.deliver(PRODUCT, source, profile.deploy, "try0000000000")
        result |= {"profile": profile.ref, "url": delivered.url, "seconds": round(time.monotonic() - started, 1)}
        host = f"{PRODUCT}.{target.domain}"
        token = delivered.token
        basic = base64.b64encode(f"buildia:{token}".encode()).decode()
        checks["鍵なしは 401"] = get(host, "/health") == 401
        checks["Bearer の鍵で /health が 200"] = get(host, "/health", f"Bearer {token}") == 200
        checks["Basic 認証で /health が 200"] = get(host, "/health", f"Basic {basic}") == 200
        checks["違う鍵は 401"] = get(host, "/health", "Bearer wrong") == 401
        checks["知らない名前は 404"] = get(f"nobody.{target.domain}", "/health") == 404
        checks["台帳は持ち主だけが読める"] = (target.folder / "deployments.json").stat().st_mode & 0o077 == 0
        target.remove(PRODUCT)
        checks["消したら開けない"] = get(host, "/health", f"Bearer {token}") == 404
    except Exception:
        (OUT / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        checks["途中で止まらなかった"] = False
    finally:
        try:
            target.teardown()
        except Exception:
            (OUT / "cleanup-error.txt").write_text(traceback.format_exc(), encoding="utf-8")
            checks["片付けられた"] = False
    result["passed"] = bool(checks) and all(checks.values())
    (OUT / "checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
