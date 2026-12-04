# Home Assistant builds this on install. The base is Keystone's own all-in-one image
# (Keystone plus the PostgreSQL search database UniFi Protect uses for Find Anything),
# published for amd64 and arm64. To update Keystone, change the tag here and the
# version in config.yaml.
FROM ghcr.io/seearms/keystone-aio:0.1.1

LABEL org.opencontainers.image.title="Keystone Home Assistant add-on" \
      org.opencontainers.image.source="https://github.com/mtan93/keystone-ha-addon" \
      org.opencontainers.image.licenses="Apache-2.0"

# Intel iGPU acceleration (amd64 only): OpenVINO, OpenCL and VA-API drivers.
COPY install-intel-gpu.sh /tmp/install-intel-gpu.sh
RUN sh /tmp/install-intel-gpu.sh && rm /tmp/install-intel-gpu.sh

# Patch Keystone: make its 120-second time limit for live events configurable (Event time
# limit), and use the part of a clip that Protect cuts short.
COPY patch-keystone.py /tmp/patch-keystone.py
RUN python3 /tmp/patch-keystone.py && rm /tmp/patch-keystone.py

COPY ha-entrypoint.py /usr/local/bin/ha-entrypoint
RUN chmod 0755 /usr/local/bin/ha-entrypoint

# UniFi Protect adopts Keystone on TCP 8080. The first start downloads about 1.6 GB of
# models, hence the long start period.
HEALTHCHECK --interval=60s --timeout=10s --start-period=20m --retries=5 \
    CMD ["python3", "-c", "import socket; socket.create_connection(('127.0.0.1', 8080), 5).close()"]

ENTRYPOINT ["tini", "--", "/usr/local/bin/ha-entrypoint"]
