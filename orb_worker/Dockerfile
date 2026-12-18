FROM debian:13-slim
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash ca-certificates coreutils curl findutils git jq sudo util-linux \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --user-group --shell /bin/bash user \
    && echo 'user ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/orb \
    && chmod 0440 /etc/sudoers.d/orb \
    && curl -fsSL https://ampcode.com/install.sh | AMP_HOME=/usr/local bash \
    && amp orb bootstrap --help >/dev/null
COPY run.sh /usr/local/bin/orb-worker
COPY ha /usr/local/bin/ha
WORKDIR /home/user
ENTRYPOINT ["/usr/local/bin/orb-worker"]
