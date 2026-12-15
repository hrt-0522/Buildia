"""api/openapi.json を FastAPI から書き出す。--check は食い違いがあれば 1 で終わる（憲章 C1）。"""

import json
import sys
from pathlib import Path

from opentelemetry.sdk.trace import TracerProvider

from app.api import create_app

PATH = Path(__file__).resolve().parent.parent / "api" / "openapi.json"


def render() -> str:
    return json.dumps(create_app(TracerProvider()).openapi(), ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str]) -> int:
    text = render()
    if "--check" in argv:
        if not PATH.exists() or PATH.read_text(encoding="utf-8") != text:
            print("api/openapi.json がコードと合わない。uv run python tools/export_openapi.py で作り直す")
            return 1
        return 0
    PATH.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
