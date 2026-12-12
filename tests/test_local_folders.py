"""Mac の置き場所の既定は、新しい名前（application-creator-home）にする（#188、#94）。"""

from pathlib import Path

import try_real_eval
import try_service
import try_speed

HOME = Path.home() / "Private" / "Tech" / "Dev" / "application-creator-home"


def test_the_resident_root_defaults_to_the_new_name() -> None:
    assert try_service.DEFAULT_ROOT == HOME
    assert try_speed.DEFAULT_ROOT == HOME
    assert try_real_eval.DEFAULT_ROOT == HOME


def test_documents_do_not_point_at_the_old_folders() -> None:
    root = Path(__file__).resolve().parent.parent
    for path in [root / "CLAUDE.md", *(root / "docs").glob("*.md"), *(root / "tools").glob("try_*.py")]:
        text = path.read_text(encoding="utf-8")
        assert "Dev/baton" not in text, path
        assert "baton-home" not in text, path
