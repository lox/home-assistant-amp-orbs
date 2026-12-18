FROM debian:13-slim
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash ca-certificates coreutils curl findutils git jq python3 ripgrep sudo util-linux \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --user-group --shell /bin/bash user \
    && echo 'user ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/orb \
    && chmod 0440 /etc/sudoers.d/orb \
    && curl -fsSL https://ampcode.com/install.sh | AMP_HOME=/usr/local bash \
    && amp orb bootstrap --help >/dev/null
COPY run.sh /usr/local/bin/orb-admin
COPY ha /usr/local/bin/ha
RUN for name in ha-info ha-check ha-restart ha-api; do ln -s ha /usr/local/bin/$name; done
WORKDIR /home/user
ENTRYPOINT ["/usr/local/bin/orb-admin"]
