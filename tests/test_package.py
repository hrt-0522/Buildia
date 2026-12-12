"""パッケージの土台。層ごとに import できることを確かめる（向きの検査は lint-imports）。"""

import importlib

import pytest

LAYERS = [
    "buildia.core",
    "buildia.agent",
    "buildia.adapters",
    "buildia.runner",
    "buildia.server",
]


@pytest.mark.parametrize("name", LAYERS)
def test_layer_imports(name: str) -> None:
    module = importlib.import_module(name)
    assert module.__doc__, f"{name} に役目の説明がない"
