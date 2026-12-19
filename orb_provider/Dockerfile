FROM debian:13-slim
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl python3 \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSL https://ampcode.com/install.sh | AMP_HOME=/usr/local bash \
    && amp orb provider --help | grep -F -- '--health-address'
COPY run.py dispatch.py index.html /opt/provider/
ENTRYPOINT ["python3", "/opt/provider/run.py"]
