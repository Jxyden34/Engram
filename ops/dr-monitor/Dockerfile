ARG LIBRARY_REGISTRY=docker.io
FROM ${LIBRARY_REGISTRY}/library/postgres:18-bookworm@sha256:d61945156bb80d74caf2b77220d826eca2c1bc4e28fc8d9a4b3b7addd490ad3d

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       openssl \
       tar \
       gzip \
       coreutils \
       findutils \
       rclone \
       jq \
       ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY monitor.sh /usr/local/bin/monitor.sh
RUN chmod +x /usr/local/bin/monitor.sh

CMD ["/usr/local/bin/monitor.sh"]
