"""常駐の設置（M8、tools/try_service.py）：既存のプロダクトを、動かしたときの場所のまま登録する。"""

import subprocess
from pathlib import Path

import try_service

from baton.adapters import products
from tests.helpers import make_repo


def test_an_existing_product_is_registered_in_place(tmp_path: Path) -> None:
    old = tmp_path / "runs" / "products" / "lightcycle-game"
    repo = make_repo(old / "lightcycle-game")
    subprocess.run(["git", "remote", "add", "origin", "https://github.com/o/lightcycle-game.git"], cwd=repo, check=True)
    (old / "home").mkdir()
    (old / "home" / "state.db").write_text("x")
    root = tmp_path / "root"
    try_service.import_product(root, old, "光のバイクのネット対戦")
    [info] = products.listed(root)
    assert (info.name, info.title, info.repo_url) == (
        "lightcycle-game",
        "光のバイクのネット対戦",
        "https://github.com/o/lightcycle-game",
    )
    # 作業ツリーは絶対の道で元のリポジトリを指すので、動かさずにつなぐ
    assert products.home_of(root, "lightcycle-game").resolve() == (old / "home").resolve()
    assert products.repo_of(root, "lightcycle-game").resolve() == repo.resolve()
    try_service.import_product(root, old, "光のバイクのネット対戦")  # 2 回目は何もしない
    assert len(products.listed(root)) == 1
