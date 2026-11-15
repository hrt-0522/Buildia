"""パッケージの土台。層ごとに import できることを確かめる（向きの検査は lint-imports）。"""

import importlib

import pytest

LAYERS = ["baton.core", "baton.agent", "baton.adapters", "baton.runner", "baton.server"]


@pytest.mark.parametrize("name", LAYERS)
def test_layer_imports(name: str) -> None:
    module = importlib.import_module(name)
    assert module.__doc__, f"{name} に役目の説明がない"
