"""uv run python -m app で起こす。"""

import uvicorn

from app import settings
from app.api import create_app


def main() -> None:
    config = settings.load()
    uvicorn.run(create_app(), host=config.host, port=config.port)


if __name__ == "__main__":
    main()
