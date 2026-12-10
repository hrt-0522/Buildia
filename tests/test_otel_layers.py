"""観測の SDK と送り先（opentelemetry.sdk・opentelemetry.exporter）は adapters だけが使う。

ほかの層は OpenTelemetry の API だけを使う（docs/observability.md の全体の形）。import-linter は外の
パッケージの下の名前を禁じられないので、ここで import の文を読んで確かめる。
"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src" / "application_creator"
ONLY_API = ["core", "runner", "server", "roles", "agent"]
SDK = ("opentelemetry.sdk", "opentelemetry.exporter")


def imported(path: Path) -> list[str]:
    names = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
    return names


def test_only_adapters_use_the_otel_sdk() -> None:
    bad = [
        f"{path.relative_to(SRC)}: {name}"
        for layer in ONLY_API
        for path in (SRC / layer).rglob("*.py")
        for name in imported(path)
        if name.startswith(SDK)
    ]
    assert bad == []


def test_the_check_sees_the_adapter() -> None:
    assert any(n.startswith(SDK) for n in imported(SRC / "adapters" / "telemetry.py"))
