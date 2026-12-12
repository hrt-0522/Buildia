import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from calc import add  # noqa: E402


def test_add():
    assert add(1, 2) == 3
    assert add(-1, 1) == 0
