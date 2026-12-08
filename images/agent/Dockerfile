# syntax=docker/dockerfile:1
# エージェントの土台のイメージ（基本設計書 9.1 節）。tools は adapters/images.py の build_agent_image で作る。
FROM python:3.12-slim
ARG INSTALL_EMULATOR=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates procps \
 && rm -rf /var/lib/apt/lists/*

# AWS Emulator（Linux 版、基本設計書 9.4 節）。CPU に合うもの（Apple シリコンの Colima では arm64）を入れる。
# AWS を使うタスクのコンテナでだけ起動する（python -m application_creator.agent.emulator）
ENV EMULATOR_TELEMETRY=off
RUN --mount=type=secret,id=extra_ca \
    if [ "$INSTALL_EMULATOR" = "1" ]; then \
      if [ -s /run/secrets/extra_ca ]; then export CURL_CA_BUNDLE=/run/secrets/extra_ca; fi; \
      apt-get update \
      && apt-get install -y --no-install-recommends curl \
      && curl -fsSLo /tmp/aws-emulator.deb \
           "https://downloads.aws.com/aws-emulator/packages/aws-emulator/LTS/latest/aws-emulator_$(dpkg --print-architecture).deb" \
      && apt-get install -y --no-install-recommends /tmp/aws-emulator.deb \
      && rm -rf /tmp/aws-emulator.deb /var/lib/apt/lists/*; \
    fi

# uv.lock から書き出した版をそのまま入れる（requirements.txt は build_agent_image が渡す）
# extra_ca は、TLS を検査するプロキシの内側でビルドするときだけ渡す証明書（APPLICATION_CREATOR_EXTRA_CA_CERT）。ふだんは空
COPY --from=reqs requirements.txt /tmp/requirements.txt
RUN --mount=type=secret,id=extra_ca \
    if [ -s /run/secrets/extra_ca ]; then export PIP_CERT=/run/secrets/extra_ca; fi; \
    pip install --no-cache-dir --no-deps -r /tmp/requirements.txt && rm /tmp/requirements.txt

# ふつうのユーザーで動かす。読み取り専用のマウントは root でも書けないが、権限も小さくしておく
RUN useradd --uid 1000 --create-home agent \
 && mkdir -p /work /application-creator/input /application-creator/output \
 && chown agent:agent /work /application-creator/output

COPY src/application_creator /opt/application_creator/application_creator
ENV PYTHONPATH=/opt/application_creator \
    PYTHONDONTWRITEBYTECODE=1

USER agent
WORKDIR /work
ENTRYPOINT ["python", "-m", "application_creator.agent"]
