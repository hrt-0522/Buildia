# 配達のイメージ（Buildia の型 python-service@v3。基本設計書 11.10）。
# 役の道具の層（.baton/Dockerfile）とは別。アプリだけを入れ、root ではないユーザーで動かす。
FROM ghcr.io/astral-sh/uv:0.11.32-python3.12-trixie-slim
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_DEV=1 UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev && useradd --uid 10001 --no-create-home app
USER 10001
ENV APP_HOST=0.0.0.0 APP_PORT=8000
EXPOSE 8000
CMD ["/app/.venv/bin/python", "-m", "app"]
