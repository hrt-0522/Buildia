import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("calc", Path(__file__).with_name("calc.py"))
assert _spec is not None and _spec.loader is not None
calc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(calc)


def test_add():
    assert calc.add(1, 2) == 3
    assert calc.add(-1, 1) == 0
