"""M14 の確かめ（#145）：本物の役のコンテナの通信先が絞られることを、Colima の上で確かめる。利用枠は使わない。

  uv run python tools/try_egress.py

常駐のプロキシ（application-creator-egress）とぶつからないように、試しの名前とネットワークで
プロキシを起こし、内側のネットワークに入れたコンテナから外へつなごうとする。終わったら片付ける。

結果はすべて runs/M14-egress/ に残す（人に画面の出力を写してもらわない）。
  checks.json   合否と、確かめたこと
  error.txt     途中で止まったときの、止まった場所（traceback）
"""

import json
import sys
import traceback
import uuid
from pathlib import Path

from application_creator.adapters import egress
from application_creator.adapters.containers import ContainerSpec, DockerContainers
from application_creator.adapters.images import ensure_agent_image
from application_creator.core import egress as rules

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M14-egress"

# 内側のコンテナで動かす台本。プロキシには CONNECT の最初の行だけを聞く（TLS は張らない）
PROBE = f"""
import json, socket, time

def ask(port, host, hport):
    deadline = time.time() + 30
    while True:
        try:
            s = socket.create_connection(({rules.ALIAS!r}, port), timeout=10)
            break
        except OSError:
            if time.time() > deadline:
                return "no proxy"
            time.sleep(0.5)
    with s:
        s.settimeout(20)
        s.sendall(f"CONNECT {{host}}:{{hport}} HTTP/1.1\\r\\nHost: {{host}}:{{hport}}\\r\\n\\r\\n".encode())
        data = b""
        try:
            while b"\\r\\n" not in data:
                chunk = s.recv(1024)
                if not chunk:
                    break
                data += chunk
        except OSError:
            pass
        return data.split(b"\\r\\n")[0].decode("latin-1")

def direct(host, port):
    try:
        socket.create_connection((host, port), timeout=5).close()
        return True
    except OSError:
        return False

S, W = {rules.STRICT_PORT}, {rules.WEB_PORT}
print(json.dumps({{
    "direct_ip": direct("1.1.1.1", 443),
    "direct_name": direct("pypi.org", 443),
    "strict_api": ask(S, "api.anthropic.com", 443),
    "strict_pypi": ask(S, "pypi.org", 443),
    "strict_other": ask(S, "example.com", 443),
    "strict_port": ask(S, "pypi.org", 80),
    "web_other": ask(W, "example.com", 443),
    "web_port": ask(W, "example.com", 80),
    "web_metadata": ask(W, "169.254.169.254", 443),
}}))
"""


def look(image: str, network: str) -> dict[str, object]:
    """内側のネットワーク（network）にコンテナを 1 つ起こし、外へつなごうとした結果を返す。"""
    outcome = DockerContainers().run(
        ContainerSpec(
            image=image,
            mounts=[],
            env={},
            network=True,
            network_name=network,
            entrypoint=["python", "-c", PROBE],
            labels={"application_creator.role": "egress-probe"},
        ),
        180,
    )
    seen: dict[str, object] = json.loads(outcome.logs.strip().splitlines()[-1])
    return seen


def judge(seen: dict[str, object]) -> dict[str, bool]:
    """結果から、確かめたことと合否。"""
    ok, no = "HTTP/1.1 200", "HTTP/1.1 403"
    return {
        "外のアドレスへ直接つながらない": seen["direct_ip"] is False,
        "外の名前へ直接つながらない": seen["direct_name"] is False,
        "Anthropic の API はプロキシを通る": str(seen["strict_api"]).startswith(ok),
        "パッケージの置き場はプロキシを通る": str(seen["strict_pypi"]).startswith(ok),
        "ほかの名前は断られる": str(seen["strict_other"]).startswith(no),
        "443 のほかのポートは断られる": str(seen["strict_port"]).startswith(no),
        "調査役の口は公開の名前を通す": str(seen["web_other"]).startswith(ok),
        "調査役の口でも 443 のほかは断られる": str(seen["web_port"]).startswith(no),
        "調査役の口でもアドレスの直書きは断られる": str(seen["web_metadata"]).startswith(no),
    }


def try_once() -> dict[str, bool]:
    image = ensure_agent_image()  # 常駐の fleet と同じイメージ（作り直さずに済む）
    suffix = uuid.uuid4().hex[:8]
    name, network = f"{egress.NAME}-try-{suffix}", f"{egress.NETWORK}-try-{suffix}"
    try:
        seen = look(image, egress.ensure(image, name=name, network=network))
    finally:
        egress.stop(name=name, network=network)
    write_json("probe.json", seen)
    return judge(seen)


def write_json(name: str, data: object) -> None:
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        checks = try_once()
    except Exception:
        (OUT / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        write_json("checks.json", {"passed": False, "stopped": "error.txt を見る"})
        print(f"== 途中で止まった。記録：{OUT}")
        return 1
    passed = all(checks.values())
    write_json("checks.json", {"passed": passed, "checks": checks})
    print(f"== {'合格' if passed else '不合格'}。記録：{OUT}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
