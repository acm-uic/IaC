# Combined Harbor image

Prototype image that runs Harbor 2.16 services in one container. PostgreSQL and Valkey stay outside the image.

The build starts from `goharbor/harbor-core:v2.16.0` and copies jobservice, registry, registryctl, portal, and Trivy from the matching official images. nginx and Python come from Photon 5. Every upstream image is pinned by digest. The Dockerfile builds `linux/amd64` and `linux/arm64`.

## Start

Mount one volume at `/data`. Harbor's own layout lives there: registry blobs, secrets, job logs, and the Trivy cache.

Required settings:

| Variable | Purpose |
| --- | --- |
| `HARBOR_HOSTNAME` | Public hostname. Not `localhost` or `127.0.0.1`. |
| `HARBOR_ADMIN_PASSWORD` | Initial admin password. `HARBOR_ADMIN_PASSWORD_FILE` is also accepted. |
| `HARBOR_DB_HOST` | External PostgreSQL host. |
| `HARBOR_DB_PASSWORD` | Database password. `HARBOR_DB_PASSWORD_FILE` is also accepted. |
| `HARBOR_REDIS_HOST` | External Valkey host, or `host:port`. |

Optional settings include `HARBOR_DB_PORT`, `HARBOR_DB_NAME`, `HARBOR_DB_USERNAME`, `HARBOR_DB_SSLMODE`, `HARBOR_REDIS_PASSWORD`, `HARBOR_REDIS_USERNAME`, `HARBOR_EXTERNAL_URL`, `HARBOR_TLS_CERT`, and `HARBOR_TLS_KEY`.

s6-overlay waits for PostgreSQL and Valkey, runs Harbor's prepare tool with `external_database` and `external_redis`, then starts the services. Each service gets only its own environment.

The proxy listens on 8080, and on 8443 when TLS files are mounted. Internal services use separate ports on `127.0.0.1`.

## Build

```bash
docker buildx build --platform linux/amd64,linux/arm64 -t harbor-prototype images/harbor
```
