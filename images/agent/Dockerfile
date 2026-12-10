# syntax=docker/dockerfile:1
# エージェントの土台のイメージ（基本設計書 9.1 節）。tools は adapters/images.py の build_agent_image で作る。
# 土台はダイジェストで固定する（#146）。Dependabot（docker）が新しいダイジェストの PR を出す
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ARG INSTALL_EMULATOR=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates procps \
 && rm -rf /var/lib/apt/lists/*

# AWS Emulator（Linux 版、基本設計書 9.4 節）。CPU に合うもの（Apple シリコンの Colima では arm64）を入れる。
# AWS を使うタスクのコンテナでだけ起動する（python -m application_creator.agent.emulator）
# 版を固定し、取ってきたものを SHA-256 で確かめる（#146）。版の一覧は LTS/versions.json。
# セキュリティの直しは最新版にしか出ないので、上げるときは版と 2 つのハッシュを一緒に変える（docs/dependencies.md）
ARG AWS_EMULATOR_VERSION=1.0.1172-1
ARG AWS_EMULATOR_SHA256_AMD64=be1d53a9aa220408d4c60aaf3ba50be31b544234e28bf145565bb0425f729ea9
ARG AWS_EMULATOR_SHA256_ARM64=3aa14fc58fd93e13d65756c82094d693373cd84cd91482354dc6a96f16299066
ENV EMULATOR_TELEMETRY=off
RUN --mount=type=secret,id=extra_ca \
    if [ "$INSTALL_EMULATOR" = "1" ]; then \
      if [ -s /run/secrets/extra_ca ]; then export CURL_CA_BUNDLE=/run/secrets/extra_ca; fi; \
      arch="$(dpkg --print-architecture)"; \
      case "$arch" in \
        amd64) sum="$AWS_EMULATOR_SHA256_AMD64" ;; \
        arm64) sum="$AWS_EMULATOR_SHA256_ARM64" ;; \
        *) echo "AWS Emulator の無い CPU：$arch" >&2; exit 1 ;; \
      esac; \
      apt-get update \
      && apt-get install -y --no-install-recommends curl \
      && curl -fsSLo /tmp/aws-emulator.deb \
           "https://downloads.aws.com/aws-emulator/packages/aws-emulator/LTS/aws-emulator_${AWS_EMULATOR_VERSION}_${arch}.deb" \
      && echo "$sum  /tmp/aws-emulator.deb" | sha256sum -c - \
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
