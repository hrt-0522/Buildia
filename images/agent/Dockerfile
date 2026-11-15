# syntax=docker/dockerfile:1
# エージェントの土台のイメージ（基本設計書 9.1 節）。tools は adapters/images.py の build_agent_image で作る。
# AWS Emulator は、AWS を使うタスクを動かす段で足す。
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# uv.lock から書き出した版をそのまま入れる（requirements.txt は build_agent_image が渡す）
# extra_ca は、TLS を検査するプロキシの内側でビルドするときだけ渡す証明書（BATON_EXTRA_CA_CERT）。ふだんは空
COPY --from=reqs requirements.txt /tmp/requirements.txt
RUN --mount=type=secret,id=extra_ca \
    if [ -s /run/secrets/extra_ca ]; then export PIP_CERT=/run/secrets/extra_ca; fi; \
    pip install --no-cache-dir --no-deps -r /tmp/requirements.txt && rm /tmp/requirements.txt

# ふつうのユーザーで動かす。読み取り専用のマウントは root でも書けないが、権限も小さくしておく
RUN useradd --uid 1000 --create-home agent \
 && mkdir -p /work /baton/input /baton/output \
 && chown agent:agent /work /baton/output

COPY src/baton /opt/baton/baton
ENV PYTHONPATH=/opt/baton \
    PYTHONDONTWRITEBYTECODE=1

USER agent
WORKDIR /work
ENTRYPOINT ["python", "-m", "baton.agent"]
