"""試しで作った GitHub のリポジトリを消す（人に頼まれたときだけ。消したら戻せない）。受け口から動かす：

  {"kind": "try", "script": "try_delete_repos.py", "args": ["baton-trial-…", "repo"]}

消してよいのは、Application Creator の試しの名前（baton-trial-…）と、道具の誤りで作った「repo」だけ。それ以外の名前が
1 つでもあれば、何も消さずに止まる。消す前に、持ち主が自分で、private であることを確かめる。
結果は runs/delete-repos.json。
"""

import json
import re
import sys
from pathlib import Path

import httpx

from application_creator.adapters.github import GitHub
from application_creator.adapters.keychain import GITHUB_PAT_SERVICE, read_secret

ROOT = Path(__file__).resolve().parent.parent
TRIAL = re.compile(r"^baton-trial-[0-9a-z-]*[0-9]{8}-[0-9]{6}$")
MISTAKES = {"repo"}  # try_product.py の誤りで作った（#75 で直した）


def deletable(name: str) -> bool:
    return bool(TRIAL.match(name)) or name in MISTAKES


def main(names: list[str]) -> int:
    if not names or (bad := [n for n in names if not deletable(n)]):
        raise SystemExit(f"消してよい名前ではない：{names if not names else bad}")
    pat = read_secret(GITHUB_PAT_SERVICE)
    owner = GitHub("-", "-", pat).login()
    http = httpx.Client(
        base_url="https://api.github.com",
        headers={"Authorization": f"Bearer {pat}", "Accept": "application/vnd.github+json"},
        timeout=30,
    )
    results: dict[str, str] = {}
    for name in names:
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
    (ROOT / "runs" / "delete-repos.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0 if all(v in ("消した", "無かった") for v in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
