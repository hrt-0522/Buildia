"""本物のプロダクトを作る道具（tools/try_product.py）：試しと違い、作ったものを消さない。"""

from pathlib import Path

import pytest
import try_product


def test_an_existing_product_is_never_overwritten(tmp_path: Path) -> None:
    (tmp_path / "lightcycle").mkdir()
    request = tmp_path / "r.md"
    request.write_text("# 要求書\n", encoding="utf-8")
    code = try_product.main(["--request", str(request), "--title", "t", "--name", "lightcycle"], out_root=tmp_path)
    assert code == 2
    assert "もうある" in (tmp_path / "lightcycle-refused.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["../x", "a b", "", "x/y"])
def test_the_repository_name_is_checked(tmp_path: Path, name: str) -> None:
    with pytest.raises(SystemExit):
        try_product.main(["--request", "r.md", "--title", "t", "--name", name], out_root=tmp_path)
