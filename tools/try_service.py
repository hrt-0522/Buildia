"""M8：Buildia を Mac に常駐させ、画面（API）からアプリを作って直せるかを確かめる。受け口から動かす：

  {"kind": "try", "script": "try_service.py", "args": []}

1. 置き場所（--root。既定は ~/Private/Tech/Dev/buildia-home）に、tools/try_product.py で作ったプロダクトを、
   動かしたときの場所のまま登録する（--import。作業ツリーが絶対の道で元を指すので、動かさずにつなぐ）
2. サーバーを launchd で常駐させる（serve --root）。サーバーが fleet（ランナー）を起こす。前の fleet が
   動いていれば止め、新しいコードで起こし直させる（main を新しくしたら、この道具をもう一度動かす）
3. 確かめ（M8 の完了の条件）：
   - アプリの一覧に、取り込んだプロダクトが出る
   - 新しいアプリ（baton-trial-service-<日時>）を作ると、GitHub にリポジトリができ、要求定義の対話が始まる
   - 既存のアプリで、要求定義の対話が始まる（聞き手が答える）
画面の鍵がまだ無ければ作り、ログインの URL を runs/M8-try/login.txt（0600）に書く（docs/api.md#keys）。
止めるときは args に "--stop"（サーバーを launchd から外し、fleet を止める）。
結果は runs/M8-try/checks.json。新しいアプリの名前は、試しのリポジトリを消す道具で消せる形。
"""

import argparse
import json
import os
import signal
import sys
import time
import traceback
from pathlib import Path
from typing import Any

import httpx
import try_delete_repos

from buildia.adapters import git, products
from buildia.adapters.github import GitHub
from buildia.core.products import ProductInfo
from buildia.jobs import retention
from buildia.server import launchd
from buildia.server.keys import KeyStore

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M8-try"
DEFAULT_ROOT = Path.home() / "Private" / "Tech" / "Dev" / "buildia-home"
IMPORTS = [(ROOT / "runs" / "products" / "lightcycle-game", "光のバイクのネット対戦")]
PORTS = range(8765, 8776)
# fleet が起きるのを待つ時間。main を新しくした後は、役のイメージを作り直すので何分もかかる
FLEET_WAIT_S = 15 * 60


def delete_unused_trial_repos(root: Path) -> dict[str, str]:
    """登録に無い M8 の試しのリポジトリを GitHub から消す（#223、ADR 0062）。GitHub の失敗で設置は止めない。"""
    try:
        return try_delete_repos.sweep_unused({p.name for p in products.listed(root)})
    except Exception as e:
        return {"error": str(e)}


def import_product(root: Path, folder: Path, title: str) -> None:
    """try_product.py の置き場所（<folder>/<名前>/ がリポジトリ、<folder>/home/ が状態）を、そのまま登録する。"""
    name = folder.name
    if products.find(root, name) is not None:
        return
    repo = folder / name
    owner, repo_name = GitHub.parse_remote(git.remote_url(repo, "origin"))
    target = products.product_dir(root, name)
    target.mkdir(parents=True, exist_ok=True)
    products.home_of(root, name).symlink_to((folder / "home").resolve(), target_is_directory=True)
    products.repo_of(root, name).symlink_to(repo.resolve(), target_is_directory=True)
    info = ProductInfo(
        name=name, title=title, repo_url=f"https://github.com/{owner}/{repo_name}", created_at=time.time()
    )
    products.register(root, info)


def stop_old_fleet(root: Path) -> bool:
    """前に起こした fleet を止める（新しいコードで、サーバーに起こし直させる）。途中の実行は、起こし直したあとに
    ランナーがやり直す（基本設計書 8.3 節）。止まった（か、もともと動いていなかった）なら True。"""
    try:
        pid = int(json.loads((root / "fleet.json").read_text(encoding="utf-8"))["pid"])
    except (OSError, ValueError, KeyError):
        return True
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    for _ in range(60):  # 30 秒まで待つ
        time.sleep(0.5)
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
    return False


def health_of(port: int) -> dict[str, Any] | None:
    """そのポートのサーバーの health。今の版（/api/v1/health）、無ければ前の版（/api/health）。"""
    for path in ("/api/v1/health", "/api/health"):
        try:
            body = httpx.get(f"http://127.0.0.1:{port}{path}", timeout=3).json()
        except (httpx.HTTPError, ValueError):
            continue
        if isinstance(body, dict) and body.get("ok") is True:
            return body
    return None


def choose_port(root: Path) -> int:
    """画面のポート。URL がなるべく変わらないように選ぶ。

    1. この root の Buildia がもう動いていれば、そのポート（手前に空きがあっても移らない）
    2. 前に使ったポート（checks.json の url）が空いていれば、それ
    3. 最初に空いているポート
    """
    used = [port for port in PORTS if launchd.port_in_use(port)]
    for port in used:
        if launchd.is_buildia_health(health_of(port), root):
            return port
    last = last_port()
    if last is not None and last in PORTS and last not in used:
        return last
    for port in PORTS:
        if port not in used:
            return port
    raise RuntimeError(f"{PORTS.start}〜{PORTS.stop - 1} のポートが全部ふさがっている")


def last_port() -> int | None:
    """前の設置の checks.json の url のポート。読めなければ None。"""
    try:
        url = json.loads((OUT / "checks.json").read_text(encoding="utf-8"))["url"]
        return int(str(url).rsplit(":", 1)[1].split("/")[0])
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None


def wait_for(fn: Any, timeout_s: float, every_s: float = 3.0) -> Any:
    deadline = time.monotonic() + timeout_s
    last: Exception | None = None
    while time.monotonic() < deadline:
        try:
            if (value := fn()) is not None:
                return value
        except httpx.HTTPError as exc:
            last = exc
        time.sleep(every_s)
    raise TimeoutError(f"{timeout_s} 秒待っても進まなかった（{last}）")


def interview_answered(http: httpx.Client, name: str, title: str, text: str) -> dict[str, Any]:
    """そのアプリで要求定義の対話を始め、聞き手が答えるまで待つ。"""
    made = http.post(f"/api/v1/products/{name}/interviews", json={"title": title, "text": text})
    made.raise_for_status()
    iid = made.json()["interview_id"]

    def answered() -> dict[str, Any] | None:
        detail = http.get(f"/api/v1/products/{name}/interviews/{iid}").json()
        speakers = [m["speaker"] for m in detail.get("messages", [])]
        return detail if detail.get("status") in ("waiting_input", "waiting_human") and len(speakers) > 1 else None

    return dict(wait_for(answered, 15 * 60, 10))


def screen_login(root: Path, port: int) -> str:
    """画面の鍵が無ければ作り、ログインの URL を login.txt（本人だけが読める）に書く。

    鍵はハッシュしか残らないので、作り直さずにポートだけ直せるよう、login.txt の鍵がまだ使えればそれを使う。
    """
    store = KeyStore(root)
    path = OUT / "login.txt"
    secret = path.read_text(encoding="utf-8").strip().rpartition("#")[2] if path.exists() else ""
    key = store.verify(secret)
    if key is None or key.entry != "screen" or key.revoked_at is not None:
        if any(k.entry == "screen" and k.revoked_at is None for k in store.listed()):
            return "画面の鍵はもうある（無くしたら keys revoke して、この道具をもう一度）"
        secret, key = store.create("画面", "screen", ["read", "operate", "admin"])
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(f"http://127.0.0.1:{port}/login#{secret}\n")
    os.chmod(path, 0o600)
    return f"{path.relative_to(ROOT)} を開く（鍵 {key.key_id}、ポート {port}）"


def existing_product(listed: list[dict[str, Any]], new: str) -> str | None:
    """確かめに使う既存のアプリ：登録されているもののうち、今作ったもの以外の最初の 1 つ。無ければ None。"""
    return next((p["name"] for p in listed if p["name"] != new), None)


def check(root: Path, port: int) -> dict[str, object]:
    """確かめの間だけ使う CLI の鍵で API を呼ぶ。終わったら取り消す。"""
    store = KeyStore(root)
    secret, key = store.create("try_service", "cli", ["read", "operate"])
    try:
        return checked(root, port, secret)
    finally:
        store.revoke(key.key_id)


def checked(root: Path, port: int, secret: str) -> dict[str, object]:
    http = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30, headers={"Authorization": f"Bearer {secret}"})
    health = wait_for(lambda: http.get("/api/v1/health").json(), 120)

    def fleet_up() -> dict[str, Any] | None:
        fleet: dict[str, Any] = http.get("/api/v1/fleet").json()
        if not fleet["alive"]:
            return None
        return {"fleet_alive": True, "products": http.get("/api/v1/products", params={"limit": 200}).json()["items"]}

    listed = wait_for(fleet_up, FLEET_WAIT_S)
    new = time.strftime("baton-trial-service-%Y%m%d-%H%M%S")
    res = http.post("/api/v1/products", json={"name": new, "title": "M8 の確かめ（消してよい）"})
    res.raise_for_status()

    def registered() -> dict[str, Any] | None:
        rows = {p["name"]: p for p in http.get("/api/v1/products", params={"limit": 200}).json()["items"]}
        return rows.get(new)

    made = wait_for(registered, 5 * 60, 5)
    text = "（Buildia の動作の確かめです）この対話は M8 の確かめのためのものです。最初の返事をもらえれば十分です。"
    fresh = interview_answered(http, new, "M8 の確かめ", text)
    old = existing_product(listed["products"], new)
    checks: dict[str, bool] = {
        "サーバーが常駐した（この root）": launchd.is_buildia_health(health, root),
        "ランナー（fleet）が動いている": listed["fleet_alive"] is True,
        "新しいアプリのリポジトリができた": bool(made.get("repo_url")),
        "新しいアプリで要求定義の対話が始まった": fresh["status"] == "waiting_input",
    }
    replies = {new: [m["text"][:300] for m in fresh["messages"] if m["speaker"] != "human"]}
    if old is not None:  # 登録されている既存のアプリがあるときだけ確かめる
        existing = interview_answered(http, old, "M8 の確かめ（返事だけ）", text)
        checks[f"既存のアプリ（{old}）で要求定義の対話が始まった"] = existing["status"] == "waiting_input"
        replies[old] = [m["text"][:300] for m in existing["messages"] if m["speaker"] != "human"]
    return {"new_product": new, "existing_product": old, "checks": checks, "replies": replies}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="try_service.py")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--no-check", action="store_true", help="置くだけで、確かめない")
    parser.add_argument(
        "--stop", action="store_true", help="常駐を止める（サーバーを launchd から外し、fleet を止める）"
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.stop:
        launchd.uninstall()
        stop_old_fleet(root)
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        root.mkdir(parents=True, exist_ok=True)
        for folder, title in IMPORTS:
            if folder.exists():
                import_product(root, folder, title)
        port = choose_port(root)
        plist = launchd.install(root, port, "--root")
        # fleet が止まっている間に、試しのアプリの古いものを removed/ へ移す（最新 3 つを残す。#204、ADR 0107）
        stopped = stop_old_fleet(root)
        retired = retention.retire_trial_apps(root, keep=retention.TRIAL_KEEP - 1) if stopped else []
        # 登録から外れた試しのアプリは、GitHub のリポジトリも消す（#223、ADR 0062）
        deleted = delete_unused_trial_repos(root) if stopped else {}
        result: dict[str, object] = {
            "root": str(root),
            "retired_trial_apps": retired,
            "deleted_trial_repos": deleted,
            "plist": str(plist),
            "url": f"http://127.0.0.1:{port}",
            "login": screen_login(root, port),
        }
        if not args.no_check:
            result.update(check(root, port))
    except BaseException:
        (OUT / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        (OUT / "checks.json").write_text(json.dumps({"passed": False, "stopped": "error.txt を見る"}), encoding="utf-8")
        return 1
    checks = result.get("checks", {})
    assert isinstance(checks, dict)
    result = {"passed": all(checks.values()), **result}
    (OUT / "checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
