FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# Agent SDK は Claude Code の CLI を同梱している（0.2.182 は CLI 2.1.325）
RUN pip install --no-cache-dir claude-agent-sdk==0.2.182

# Claude Code は root での権限の省略を嫌うので、ふつうのユーザーで動かす
RUN useradd --create-home agent \
 && mkdir -p /work /out \
 && chown agent:agent /work /out
USER agent
WORKDIR /work

COPY --chown=agent:agent check.py /opt/spike/check.py
ENTRYPOINT ["python", "/opt/spike/check.py"]
