# python-service@v3：役のコンテナに uv を入れる。土台のイメージは Debian と Python 3.12（python:3.12-slim）
ARG BASE
FROM ${BASE}
USER root
RUN pip install --no-cache-dir uv==0.11.32
USER agent
