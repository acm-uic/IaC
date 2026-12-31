# Combined Harbor 2.16 image for linux/amd64 and linux/arm64.
# Each upstream image is pinned by its multi-arch index digest.

ARG HARBOR_CORE_IMAGE=goharbor/harbor-core:v2.16.0@sha256:0cf4b2269955cb88b0617518573426383705cc9ed54af2801a0a26afc95a3a71
ARG HARBOR_JOBSERVICE_IMAGE=goharbor/harbor-jobservice:v2.16.0@sha256:72f2ea2daf9f4279be54775090d2dcb6834e111ac635df8f6a88d13536785f60
ARG HARBOR_REGISTRY_IMAGE=goharbor/registry-photon:v2.16.0@sha256:e345b0283d520a567c2fdaf91497d8928e0453f2880c14541e13330e6ba16c9a
ARG HARBOR_REGISTRYCTL_IMAGE=goharbor/harbor-registryctl:v2.16.0@sha256:6763c946ced0434b3c98f051003a25ed38724c8187a46a3917e1ded6826d3c12
ARG HARBOR_PORTAL_IMAGE=goharbor/harbor-portal:v2.16.0@sha256:58f6b3f0e2a1ba17c1305e76a817421647fba10671030b8b5aa1cf7819d5eecd
ARG HARBOR_TRIVY_IMAGE=goharbor/trivy-adapter-photon:v2.16.0@sha256:b074ef1da4e69bb1d5bb489db36dabea96c57fdac71e689078e9589847f869ae
ARG HARBOR_PREPARE_IMAGE=goharbor/prepare:v2.16.0@sha256:c21cd339f1dd5ac60c6d91f397675660f634726c0bf8cab5d3a1d4f1da124b28

FROM ${HARBOR_JOBSERVICE_IMAGE} AS jobservice
FROM ${HARBOR_REGISTRY_IMAGE} AS registry
FROM ${HARBOR_REGISTRYCTL_IMAGE} AS registryctl
FROM ${HARBOR_PORTAL_IMAGE} AS portal
FROM ${HARBOR_TRIVY_IMAGE} AS trivy
FROM ${HARBOR_PREPARE_IMAGE} AS prepare
FROM ${HARBOR_CORE_IMAGE}

ARG TARGETARCH
ARG S6_OVERLAY_VERSION=3.2.3.2
ARG S6_OVERLAY_NOARCH_SHA256=5379750ed30a84bbd2e2dd74847ba6b5bd29cd0b2e3ea2ec58049b57eb2eda12
ARG S6_OVERLAY_X86_64_SHA256=e6befcc96a437a3831386ecfc51808c5d3e939dc5fe3c02ae9284599e8aa2408
ARG S6_OVERLAY_AARCH64_SHA256=b17f17a82e7a515c682a91edaf2ffdabb73f891981b6c1fd712115693a2f8b4c

USER root

# nginx and Python come from the same Photon 5 packages Harbor's own images use.
# xz unpacks s6-overlay. shadow supplies user tools for the nginx and scanner accounts.
# Official Harbor images all use UID 10000. Combined image keeps that UID for
# harbor, nginx, and scanner so /data ownership stays consistent.
RUN tdnf install -y nginx python3 python3-PyYAML python3-jinja2 python3-click python3-packaging xz shadow \
 && tdnf clean all \
 && (id nginx >/dev/null 2>&1 || useradd --no-log-init -o -r -u 10000 -g harbor -m -d /home/nginx -s /bin/bash nginx) \
 && usermod -o -u 10000 -g harbor -d /home/nginx -s /bin/bash nginx \
 && mkdir -p /home/nginx \
 && chown nginx:harbor /home/nginx \
 && (id scanner >/dev/null 2>&1 || useradd --no-log-init -o -m -r -g harbor -u 10000 -s /bin/bash scanner) \
 && ln -sf /dev/stdout /var/log/nginx/access.log \
 && ln -sf /dev/stderr /var/log/nginx/error.log \
 && mkdir -p /etc/registry /etc/core /etc/jobservice /etc/registryctl \
        /etc/harbor/proxy /etc/harbor/portal /harbor_cust_cert \
        /input /config /compose_location /data \
 && ln -sfn / /hostfs

COPY --from=jobservice /harbor/harbor_jobservice /harbor/harbor_jobservice
COPY --from=registry /usr/bin/registry_DO_NOT_USE_GC /usr/bin/registry_DO_NOT_USE_GC
COPY --from=registryctl /home/harbor/harbor_registryctl /home/harbor/harbor_registryctl
COPY --from=portal /usr/share/nginx/html /usr/share/nginx/html
COPY --from=trivy /usr/local/bin/trivy /usr/local/bin/trivy
COPY --from=trivy /home/scanner/bin/scanner-trivy /home/scanner/bin/scanner-trivy
COPY --from=prepare /usr/src/app /usr/src/app
COPY --from=prepare /usr/bin/htpasswd /usr/bin/htpasswd
# htpasswd from the prepare image needs apr and apr-util; the core image does not ship them.
COPY --from=prepare /usr/lib/libapr-1.so.0 /usr/lib/libapr-1.so.0.7.5 /usr/lib/
COPY --from=prepare /usr/lib/libaprutil-1.so.0 /usr/lib/libaprutil-1.so.0.6.5 /usr/lib/

# s6-overlay release tarballs, verified by the upstream SHA-256 digests.
RUN set -eux; \
    case "${TARGETARCH}" in \
      amd64) s6_arch=x86_64; s6_sha="${S6_OVERLAY_X86_64_SHA256}" ;; \
      arm64) s6_arch=aarch64; s6_sha="${S6_OVERLAY_AARCH64_SHA256}" ;; \
      *) echo "unsupported TARGETARCH=${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    curl -fsSL -o /tmp/s6-overlay-noarch.tar.xz \
      "https://github.com/just-containers/s6-overlay/releases/download/v${S6_OVERLAY_VERSION}/s6-overlay-noarch.tar.xz"; \
    curl -fsSL -o /tmp/s6-overlay-arch.tar.xz \
      "https://github.com/just-containers/s6-overlay/releases/download/v${S6_OVERLAY_VERSION}/s6-overlay-${s6_arch}.tar.xz"; \
    echo "${S6_OVERLAY_NOARCH_SHA256}  /tmp/s6-overlay-noarch.tar.xz" | sha256sum -c -; \
    echo "${s6_sha}  /tmp/s6-overlay-arch.tar.xz" | sha256sum -c -; \
    tar -C / -Jxpf /tmp/s6-overlay-noarch.tar.xz; \
    tar -C / -Jxpf /tmp/s6-overlay-arch.tar.xz; \
    rm -f /tmp/s6-overlay-noarch.tar.xz /tmp/s6-overlay-arch.tar.xz

COPY rootfs/ /
COPY prepare_wrapper.py wait_deps.py run_service.py /usr/local/lib/harbor/

RUN chmod 755 /usr/local/lib/harbor/prepare_wrapper.py \
        /usr/local/lib/harbor/wait_deps.py \
        /usr/local/lib/harbor/run_service.py \
        /harbor/harbor_jobservice \
        /home/harbor/harbor_registryctl \
        /usr/bin/registry_DO_NOT_USE_GC \
        /usr/local/bin/trivy \
        /home/scanner/bin/scanner-trivy \
        /usr/bin/htpasswd \
 && chown harbor:harbor /harbor/harbor_jobservice \
 && chown harbor:harbor /home/harbor/harbor_registryctl \
 && chown harbor:harbor /usr/bin/registry_DO_NOT_USE_GC \
 && chown scanner:harbor /usr/local/bin/trivy \
        /home/scanner/bin/scanner-trivy \
        /home/scanner \
 && chown -R nginx:harbor /usr/share/nginx/html /etc/nginx \
 && find /etc/s6-overlay/s6-rc.d -type f \( -name run -o -name up -o -name finish \) -exec chmod 755 {} +

ENV S6_KEEP_ENV=1 \
    S6_BEHAVIOUR_IF_STAGE2_FAILS=2 \
    S6_CMD_WAIT_FOR_SERVICES_MAXTIME=0 \
    LANG=en_US.UTF-8 \
    TRIVY_VERSION=v0.76.1

VOLUME ["/data"]
EXPOSE 8080 8443

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=5 \
  CMD curl --fail -s http://127.0.0.1:8080/api/v2.0/ping || curl -k --fail -s https://127.0.0.1:8443/api/v2.0/ping || exit 1

ENTRYPOINT ["/init"]
