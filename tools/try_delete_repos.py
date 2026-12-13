"""試しで作った GitHub のリポジトリを消す（消したら戻せない）。受け口から名前を渡して動かす：

  {"kind": "try", "script": "try_delete_repos.py", "args": ["baton-trial-…", "repo"]}

消してよいのは、Buildia の試しの名前（baton-trial-…）と、道具の誤りで作った「repo」だけ。それ以外の名前が
1 つでもあれば、何も消さずに止まる。消す前に、持ち主が自分で、private であることを確かめる。
結果は runs/delete-repos.json。

M8 の試しのアプリ（baton-trial-service-<日時>）は、常駐に登録されていなければ try_service.py が
sweep_unused で自動で消す（#223、ADR 0062）。
"""

import json
import re
import sys
from pathlib import Path
from typing import Any

import httpx

from buildia.adapters.github import GitHub
from buildia.adapters.keychain import GITHUB_PAT_SERVICE, read_secret

ROOT = Path(__file__).resolve().parent.parent
TRIAL = re.compile(r"^baton-trial-[0-9a-z-]*[0-9]{8}-[0-9]{6}$")
SERVICE_TRIAL = re.compile(r"^baton-trial-service-[0-9]{8}-[0-9]{6}$")
MISTAKES = {"repo"}  # try_product.py の誤りで作った（#75 で直した）


def deletable(name: str) -> bool:
    return bool(TRIAL.match(name)) or name in MISTAKES


def client(pat: str) -> httpx.Client:
    return httpx.Client(
        base_url="https://api.github.com",
        headers={"Authorization": f"Bearer {pat}", "Accept": "application/vnd.github+json"},
        timeout=30,
    )


def delete(http: httpx.Client, owner: str, names: list[str]) -> dict[str, str]:
    """名前の形・持ち主・private を確かめてから消す。"""
    results: dict[str, str] = {}
    for name in names:
        if not deletable(name):
            results[name] = "消さなかった（消してよい名前ではない）"
            continue
        res = http.get(f"/repos/{owner}/{name}")
        if res.status_code == 404:
            results[name] = "無かった"
            continue
        info = res.json()
        if info.get("owner", {}).get("login") != owner or not info.get("private"):
            results[name] = "消さなかった（自分の private のリポジトリではない）"
            continue
        gone = http.delete(f"/repos/{owner}/{name}")
        results[name] = "消した" if gone.status_code == 204 else f"消せなかった：{gone.status_code} {gone.text[:200]}"
    return results


def _owned(http: httpx.Client) -> list[dict[str, Any]]:
    repos: list[dict[str, Any]] = []
    for page in range(1, 51):
        res = http.get("/user/repos", params={"affiliation": "owner", "per_page": 100, "page": page})
        res.raise_for_status()
        batch = res.json()
        repos.extend(batch)
        if not batch:
            break
    return repos


def sweep(http: httpx.Client, owner: str, keep: set[str]) -> dict[str, str]:
    """自分の private の M8 の試しのリポジトリのうち、keep（常駐に登録中）に無いものを消す。

    ほかの試し（feature・interview など）は、別の確かめが使っている途中かもしれないので触らない。
    """
    unused = [
        r["name"]
        for r in _owned(http)
        if SERVICE_TRIAL.match(r["name"])
        and r["name"] not in keep
        and r.get("owner", {}).get("login") == owner
        and r.get("private")
    ]
    return delete(http, owner, sorted(unused))


def sweep_unused(keep: set[str]) -> dict[str, str]:
    """キーチェーンの PAT で sweep を動かす。"""
    pat = read_secret(GITHUB_PAT_SERVICE)
    return sweep(client(pat), GitHub("-", "-", pat).login(), keep)


def main(names: list[str]) -> int:
    if not names or (bad := [n for n in names if not deletable(n)]):
        raise SystemExit(f"消してよい名前ではない：{names if not names else bad}")
    pat = read_secret(GITHUB_PAT_SERVICE)
    results = delete(client(pat), GitHub("-", "-", pat).login(), names)
    (ROOT / "runs" / "delete-repos.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0 if all(v in ("消した", "無かった") for v in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
