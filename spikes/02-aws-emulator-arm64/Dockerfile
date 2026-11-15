FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# AWS Emulator の Debian パッケージ。Apple シリコンの Colima では arm64 を選ぶ
RUN ARCH="$(dpkg --print-architecture)" \
 && curl -fsSLo /tmp/aws-emulator.deb "https://downloads.aws.com/aws-emulator/packages/aws-emulator/LTS/latest/aws-emulator_${ARCH}.deb" \
 && apt-get update \
 && apt-get install -y --no-install-recommends /tmp/aws-emulator.deb \
 && rm -rf /tmp/aws-emulator.deb /var/lib/apt/lists/*

RUN pip install --no-cache-dir boto3 requests

# エージェントのコンテナと同じく、ふつうのユーザーで動かす
RUN useradd --create-home agent && mkdir -p /out && chown agent:agent /out
USER agent
ENV HOME=/home/agent EMULATOR_TELEMETRY=off

COPY --chown=agent:agent check.py /opt/spike/check.py
ENTRYPOINT ["python", "/opt/spike/check.py"]
