"""プロダクトの登録と、新しいプロダクトの依頼（基本設計書 4.2・8.3 節、v1.8）。

- 登録：<root>/products/<名前>/product.json があること。状態は home/、リポジトリの写しは repo/
- 依頼：サーバーが <root>/inbox/products/ に置く（状態は書かない）。ランナー（fleet）が受け取り、
  リポジトリを作って登録する
- fleet の生きている印は <root>/fleet.json
"""

import json
import time
import uuid
from pathlib import Path

from pydantic import ValidationError

from application_creator.core.products import PRODUCT_FILE, ProductInfo, ProductRequest


class ProductExists(ValueError):
    pass


def product_dir(root: Path, name: str) -> Path:
    return root / "products" / name


def home_of(root: Path, name: str) -> Path:
    return product_dir(root, name) / "home"


def repo_of(root: Path, name: str) -> Path:
    return product_dir(root, name) / "repo"


def register(root: Path, info: ProductInfo) -> None:
    folder = product_dir(root, info.name)
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f".{PRODUCT_FILE}.tmp"
    tmp.write_text(info.model_dump_json(indent=2), encoding="utf-8")
    tmp.replace(folder / PRODUCT_FILE)


def listed(root: Path) -> list[ProductInfo]:
    out = []
    for path in sorted((root / "products").glob(f"*/{PRODUCT_FILE}")):
        try:
            out.append(ProductInfo.model_validate_json(path.read_text(encoding="utf-8")))
        except (ValidationError, OSError):
            continue
    return out


def find(root: Path, name: str) -> ProductInfo | None:
    return next((p for p in listed(root) if p.name == name), None)


def _inbox(root: Path) -> Path:
    return root / "inbox" / "products"


def post(root: Path, request: ProductRequest) -> Path:
    """依頼を置く。同じ名前のプロダクトか依頼があれば ProductExists。"""
    if product_dir(root, request.name).exists() or any(r.name == request.name for _, r in pending(root)):
        raise ProductExists(request.name)
    inbox = _inbox(root)
    inbox.mkdir(parents=True, exist_ok=True)
    path = inbox / f"{time.time_ns()}-{uuid.uuid4().hex[:8]}.json"
    tmp = inbox / f".{path.name}.tmp"
    tmp.write_text(request.model_dump_json(), encoding="utf-8")
    tmp.replace(path)
    return path


def pending(root: Path) -> list[tuple[Path, ProductRequest]]:
    out = []
    for path in sorted(_inbox(root).glob("*.json")):
        try:
            out.append((path, ProductRequest.model_validate_json(path.read_text(encoding="utf-8"))))
        except (ValidationError, OSError):
            set_aside(path, "依頼として読めない")
    return out


def done(path: Path) -> None:
    folder = path.parent / "done"
    folder.mkdir(exist_ok=True)
    path.replace(folder / path.name)


def set_aside(path: Path, reason: str) -> None:
    folder = path.parent / "bad"
    folder.mkdir(exist_ok=True)
    path.replace(folder / path.name)
    (folder / f"{path.name}.error.txt").write_text(reason, encoding="utf-8")


def set_fleet_heartbeat(root: Path, at: float, pid: int) -> None:
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / ".fleet.json.tmp"
    tmp.write_text(json.dumps({"at": at, "pid": pid}), encoding="utf-8")
    tmp.replace(root / "fleet.json")


def fleet_heartbeat(root: Path) -> float | None:
    try:
        return float(json.loads((root / "fleet.json").read_text(encoding="utf-8"))["at"])
    except (OSError, ValueError, KeyError):
        return None
