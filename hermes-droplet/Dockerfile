# Hermes Agent (Nous) + deps for the shodan-assessment skill (Node/pptxgenjs + Python shodan).
# Native Windows isn't supported; this Linux container runs fine under Docker Desktop (WSL2).
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      curl ca-certificates git build-essential ffmpeg \
      nodejs npm python3-pip \
 && rm -rf /var/lib/apt/lists/*
# Hermes Agent (official installer: uv venv + `hermes` in ~/.local/bin)
RUN curl -fsSL https://raw.githubusercontent.com/NousResearch/hermes-agent/main/scripts/install.sh | bash
ENV PATH="/root/.local/bin:${PATH}"
# --- skill deps ---
# Node deps for the deck builders come from the engine's COMMITTED lockfile, never from a
# package name on a RUN line (see webapp/Dockerfile for the incident this rule was earned by:
# `^4` is a version nobody wrote down and the layer cache freezes it). ONE HOME.
COPY hermes-skills/shodan-assessment/package.json \
     hermes-skills/shodan-assessment/package-lock.json \
     /opt/node/
RUN cd /opt/node && npm ci --omit=dev --no-audit --no-fund
ENV NODE_PATH=/opt/node/node_modules
COPY hermes-skills/shodan-assessment/requirements.txt /tmp/engine-requirements.txt
RUN pip3 install --no-cache-dir --break-system-packages -r /tmp/engine-requirements.txt
RUN mkdir -p /root/work
# DO Qwen as an OpenAI-compatible custom endpoint (key passed at RUN time)
ENV OPENAI_BASE_URL="https://inference.do-ai.run/v1"
WORKDIR /root
CMD ["hermes"]
