#!/usr/bin/env python3
"""Generate Harbor config with the bundled prepare tool, then rewrite it for one container.

Prepare still emits the docker-compose hostnames and default ports. This wrapper
moves internal listeners onto distinct ports and points peer URLs at 127.0.0.1.
Startup fails if an expected rewrite matches nothing, so a Harbor template change
cannot silently leave two services on the same port.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

CONFIG_DIR = Path("/config")
DATA_DIR = Path("/data")
INPUT_YML = Path("/input/harbor.yml")
PREPARE = ["/usr/bin/python3", "/usr/src/app/main.py", "prepare", "--conf", str(INPUT_YML), "--with-trivy"]

# Public proxy stays on Harbor's container ports. Internal services move aside.
CORE_PORT = 8081
PORTAL_PORT = 8082
JOBSERVICE_PORT = 8083
REGISTRYCTL_PORT = 8084
TRIVY_PORT = 8085
REGISTRY_PORT = 5000


def env_or_file(name: str, default: str | None = None, required: bool = False) -> str:
    file_name = f"{name}_FILE"
    file_path = os.environ.get(file_name, "").strip()
    if file_path:
        value = Path(file_path).read_text(encoding="utf-8").strip()
    else:
        value = os.environ.get(name, default if default is not None else "").strip()
    if required and not value:
        raise SystemExit(f"missing required setting {name} or {file_name}")
    return value


def redis_host_port(value: str) -> str:
    if value.startswith("["):
        return value if "]:" in value else f"{value}:6379"
    if value.count(":") == 1:
        return value
    return f"{value}:6379"


def write_harbor_yml() -> None:
    hostname = env_or_file("HARBOR_HOSTNAME", required=True)
    if hostname in {"127.0.0.1", "localhost"}:
        raise SystemExit("HARBOR_HOSTNAME must not be localhost or 127.0.0.1")

    protocol_https = bool(env_or_file("HARBOR_TLS_CERT") and env_or_file("HARBOR_TLS_KEY"))
    config: dict = {
        "hostname": hostname,
        "http": {"port": int(env_or_file("HARBOR_HTTP_PORT", "80"))},
        "harbor_admin_password": env_or_file("HARBOR_ADMIN_PASSWORD", required=True),
        "database": {
            "password": "unused",
            "max_idle_conns": 100,
            "max_open_conns": 900,
            "conn_max_lifetime": "5m",
            "conn_max_idle_time": "0",
        },
        "data_volume": str(DATA_DIR),
        "trivy": {
            "ignore_unfixed": False,
            "skip_update": env_or_file("HARBOR_TRIVY_SKIP_UPDATE", "false").lower() == "true",
            "skip_java_db_update": False,
            "offline_scan": False,
            "security_check": "vuln",
            "insecure": False,
            "timeout": "5m0s",
        },
        "jobservice": {
            "max_job_workers": 10,
            "max_job_duration_hours": 24,
            "job_loggers": ["STD_OUTPUT", "FILE"],
            "logger_sweeper_duration": 1,
        },
        "notification": {
            "webhook_job_max_retry": 3,
            "webhook_job_http_client_timeout": 3,
        },
        "log": {
            "level": env_or_file("HARBOR_LOG_LEVEL", "info"),
            "local": {
                "rotate_count": 50,
                "rotate_size": "200M",
                "location": "/var/log/harbor",
            },
        },
        "_version": "2.16.0",
        "external_database": {
            "harbor": {
                "host": env_or_file("HARBOR_DB_HOST", required=True),
                "port": int(env_or_file("HARBOR_DB_PORT", "5432")),
                "db_name": env_or_file("HARBOR_DB_NAME", "registry"),
                "username": env_or_file("HARBOR_DB_USERNAME", "postgres"),
                "password": env_or_file("HARBOR_DB_PASSWORD", required=True),
                "ssl_mode": env_or_file("HARBOR_DB_SSLMODE", "disable"),
                "max_idle_conns": 100,
                "max_open_conns": 900,
            }
        },
        "external_redis": {
            "host": redis_host_port(env_or_file("HARBOR_REDIS_HOST", required=True)),
            "password": env_or_file("HARBOR_REDIS_PASSWORD", ""),
            "registry_db_index": 1,
            "jobservice_db_index": 2,
            "trivy_db_index": 5,
            "idle_timeout_seconds": 30,
        },
        "upload_purging": {
            "enabled": True,
            "age": "168h",
            "interval": "24h",
            "dryrun": False,
        },
        "cache": {"enabled": False, "expire_hours": 24},
    }

    redis_username = env_or_file("HARBOR_REDIS_USERNAME", "")
    if redis_username:
        config["external_redis"]["username"] = redis_username

    external_url = env_or_file("HARBOR_EXTERNAL_URL", "")
    if external_url:
        config["external_url"] = external_url

    if protocol_https:
        cert = env_or_file("HARBOR_TLS_CERT", required=True)
        key = env_or_file("HARBOR_TLS_KEY", required=True)
        if not Path(cert).is_file() or not Path(key).is_file():
            raise SystemExit("HARBOR_TLS_CERT and HARBOR_TLS_KEY must be readable files")
        config["https"] = {
            "port": int(env_or_file("HARBOR_HTTPS_PORT", "443")),
            "certificate": cert,
            "private_key": key,
        }

    INPUT_YML.parent.mkdir(parents=True, exist_ok=True)
    INPUT_YML.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")


def replace_required(path: Path, old: str, new: str, minimum: int = 1) -> None:
    if not path.is_file():
        raise SystemExit(f"expected rewrite matched nothing: missing {path}")
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    if count < minimum:
        raise SystemExit(
            f"expected rewrite matched nothing: {path} does not contain {old!r}"
        )
    path.write_text(text.replace(old, new), encoding="utf-8")


def require_absent(path: Path, needle: str) -> None:
    if path.is_file() and needle in path.read_text(encoding="utf-8"):
        raise SystemExit(f"{path} still contains {needle!r} after rewrite")


def rewrite_configs() -> None:
    core_env = CONFIG_DIR / "core" / "env"
    core_conf = CONFIG_DIR / "core" / "app.conf"
    jobservice_env = CONFIG_DIR / "jobservice" / "env"
    jobservice_conf = CONFIG_DIR / "jobservice" / "config.yml"
    registry_conf = CONFIG_DIR / "registry" / "config.yml"
    registryctl_conf = CONFIG_DIR / "registryctl" / "config.yml"
    nginx_conf = CONFIG_DIR / "nginx" / "nginx.conf"
    portal_conf = CONFIG_DIR / "portal" / "nginx.conf"
    trivy_env = CONFIG_DIR / "trivy-adapter" / "env"

    if "INTERNAL_TLS_ENABLED=true" in core_env.read_text(encoding="utf-8"):
        raise SystemExit("internal TLS needs Harbor source changes to share one network namespace")

    replace_required(core_env, "PORTAL_URL=http://portal:8080", f"PORTAL_URL=http://127.0.0.1:{PORTAL_PORT}")
    replace_required(core_env, "REGISTRY_URL=http://registry:5000", f"REGISTRY_URL=http://127.0.0.1:{REGISTRY_PORT}")
    replace_required(
        core_env,
        "REGISTRY_CONTROLLER_URL=http://registryctl:8080",
        f"REGISTRY_CONTROLLER_URL=http://127.0.0.1:{REGISTRYCTL_PORT}",
    )
    replace_required(core_env, "CORE_URL=http://core:8080", f"CORE_URL=http://127.0.0.1:{CORE_PORT}")
    replace_required(core_env, "CORE_LOCAL_URL=http://127.0.0.1:8080", f"CORE_LOCAL_URL=http://127.0.0.1:{CORE_PORT}")
    replace_required(
        core_env,
        "TOKEN_SERVICE_URL=http://core:8080/service/token",
        f"TOKEN_SERVICE_URL=http://127.0.0.1:{CORE_PORT}/service/token",
    )
    replace_required(
        core_env,
        "JOBSERVICE_URL=http://jobservice:8080",
        f"JOBSERVICE_URL=http://127.0.0.1:{JOBSERVICE_PORT}",
    )
    replace_required(
        core_env,
        "TRIVY_ADAPTER_URL=http://trivy-adapter:8080",
        f"TRIVY_ADAPTER_URL=http://127.0.0.1:{TRIVY_PORT}",
    )
    replace_required(core_env, "PORT=8080", f"PORT={CORE_PORT}")

    replace_required(core_conf, "httpport = 8080", f"httpaddr = 127.0.0.1\nhttpport = {CORE_PORT}")

    replace_required(jobservice_env, "REGISTRY_URL=http://registry:5000", f"REGISTRY_URL=http://127.0.0.1:{REGISTRY_PORT}")
    replace_required(jobservice_env, "CORE_URL=http://core:8080", f"CORE_URL=http://127.0.0.1:{CORE_PORT}")
    replace_required(
        jobservice_env,
        "REGISTRY_CONTROLLER_URL=http://registryctl:8080",
        f"REGISTRY_CONTROLLER_URL=http://127.0.0.1:{REGISTRYCTL_PORT}",
    )
    replace_required(jobservice_conf, "port: 8080", f"port: {JOBSERVICE_PORT}")

    replace_required(registry_conf, "addr: :5000", f"addr: 127.0.0.1:{REGISTRY_PORT}")
    replace_required(registryctl_conf, "port: 8080", f"port: {REGISTRYCTL_PORT}")

    replace_required(nginx_conf, "server core:8080;", f"server 127.0.0.1:{CORE_PORT};")
    replace_required(nginx_conf, "server portal:8080;", f"server 127.0.0.1:{PORTAL_PORT};")
    if "user nginx;" not in nginx_conf.read_text(encoding="utf-8"):
        nginx_conf.write_text("user nginx;\n" + nginx_conf.read_text(encoding="utf-8"), encoding="utf-8")
    replace_required(nginx_conf, "pid /tmp/nginx.pid;", "pid /tmp/harbor-proxy.pid;")
    replace_required(nginx_conf, "client_body_temp_path /tmp/client_body_temp;", "client_body_temp_path /tmp/proxy_client_body_temp;")
    replace_required(nginx_conf, "proxy_temp_path /tmp/proxy_temp;", "proxy_temp_path /tmp/proxy_proxy_temp;")

    replace_required(portal_conf, "listen 8080;", f"listen 127.0.0.1:{PORTAL_PORT};")
    if "user nginx;" not in portal_conf.read_text(encoding="utf-8"):
        portal_conf.write_text("user nginx;\n" + portal_conf.read_text(encoding="utf-8"), encoding="utf-8")
    replace_required(portal_conf, "pid /tmp/nginx.pid;", "pid /tmp/harbor-portal.pid;")
    replace_required(portal_conf, "client_body_temp_path /tmp/client_body_temp;", "client_body_temp_path /tmp/portal_client_body_temp;")
    replace_required(portal_conf, "proxy_temp_path /tmp/proxy_temp;", "proxy_temp_path /tmp/portal_proxy_temp;")

    if not trivy_env.is_file():
        raise SystemExit("expected rewrite matched nothing: missing Trivy adapter env")
    trivy_text = trivy_env.read_text(encoding="utf-8")
    if "SCANNER_API_SERVER_ADDR=" in trivy_text:
        replace_required(trivy_env, "SCANNER_API_SERVER_ADDR=:8080", f"SCANNER_API_SERVER_ADDR=127.0.0.1:{TRIVY_PORT}")
    else:
        trivy_env.write_text(
            trivy_text.rstrip() + f"\nSCANNER_API_SERVER_ADDR=127.0.0.1:{TRIVY_PORT}\n",
            encoding="utf-8",
        )

    for leftover in (
        "http://portal:8080",
        "http://registry:5000",
        "http://registryctl:8080",
        "http://core:8080",
        "http://jobservice:8080",
        "http://trivy-adapter:8080",
        "server core:8080;",
        "server portal:8080;",
    ):
        for path in (
            core_env,
            jobservice_env,
            nginx_conf,
            portal_conf,
            registry_conf,
            registryctl_conf,
            jobservice_conf,
            core_conf,
        ):
            require_absent(path, leftover)


def install_runtime_paths() -> None:
    links = {
        Path("/etc/core/app.conf"): CONFIG_DIR / "core" / "app.conf",
        Path("/etc/core/private_key.pem"): DATA_DIR / "secret" / "core" / "private_key.pem",
        Path("/etc/core/key"): DATA_DIR / "secret" / "keys" / "secretkey",
        Path("/etc/core/certificates"): CONFIG_DIR / "core" / "certificates",
        Path("/etc/core/ca"): DATA_DIR / "ca_download",
        Path("/etc/jobservice/config.yml"): CONFIG_DIR / "jobservice" / "config.yml",
        Path("/etc/registry"): CONFIG_DIR / "registry",
        Path("/etc/registryctl/config.yml"): CONFIG_DIR / "registryctl" / "config.yml",
        Path("/etc/registry/root.crt"): DATA_DIR / "secret" / "registry" / "root.crt",
        Path("/storage"): DATA_DIR / "registry",
        Path("/var/log/jobs"): DATA_DIR / "job_logs",
        Path("/harbor_cust_cert"): CONFIG_DIR / "shared" / "trust-certificates",
        Path("/home/scanner/.cache/trivy"): DATA_DIR / "trivy-adapter" / "trivy",
        Path("/home/scanner/.cache/reports"): DATA_DIR / "trivy-adapter" / "reports",
    }

    Path("/etc/core").mkdir(parents=True, exist_ok=True)
    Path("/etc/jobservice").mkdir(parents=True, exist_ok=True)
    Path("/etc/registryctl").mkdir(parents=True, exist_ok=True)
    Path("/home/scanner/.cache").mkdir(parents=True, exist_ok=True)
    Path("/var/log/harbor").mkdir(parents=True, exist_ok=True)

    # /etc/registry is a directory in the registry image; replace it with the generated tree.
    registry_link = Path("/etc/registry")
    if registry_link.is_symlink() or registry_link.is_file():
        registry_link.unlink()
    elif registry_link.is_dir():
        shutil.rmtree(registry_link)

    for dest, source in links.items():
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_symlink() or dest.is_file():
            dest.unlink()
        elif dest.is_dir() and dest != source:
            shutil.rmtree(dest)
        dest.symlink_to(source)

    proxy_dir = Path("/etc/harbor/proxy")
    portal_dir = Path("/etc/harbor/portal")
    if proxy_dir.exists():
        shutil.rmtree(proxy_dir)
    if portal_dir.exists():
        shutil.rmtree(portal_dir)
    shutil.copytree(CONFIG_DIR / "nginx", proxy_dir)
    portal_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(CONFIG_DIR / "portal" / "nginx.conf", portal_dir / "nginx.conf")
    # copytree/copy2 keep mode 0640 from prepare, but the copies are owned by root.
    # nginx runs as UID 10000 and must be able to read them.
    for tree in (proxy_dir, portal_dir):
        for dirpath, dirnames, filenames in os.walk(tree):
            os.chown(dirpath, 10000, 10000)
            os.chmod(dirpath, 0o755)
            for name in dirnames + filenames:
                path = Path(dirpath) / name
                os.chown(path, 10000, 10000)
                if path.is_dir():
                    os.chmod(path, 0o755)
                else:
                    os.chmod(path, 0o644)

    if (DATA_DIR / "secret" / "cert").is_dir():
        cert_link = Path("/etc/cert")
        if cert_link.is_symlink() or cert_link.exists():
            if cert_link.is_dir() and not cert_link.is_symlink():
                shutil.rmtree(cert_link)
            else:
                cert_link.unlink()
        cert_link.symlink_to(DATA_DIR / "secret" / "cert")


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    Path("/compose_location").mkdir(parents=True, exist_ok=True)
    Path("/hostfs").exists() or Path("/hostfs").symlink_to("/")

    write_harbor_yml()
    print("running Harbor prepare with external_database and external_redis", flush=True)
    subprocess.run(PREPARE, check=True, cwd="/usr/src/app")
    passwd = CONFIG_DIR / "registry" / "passwd"
    if not passwd.is_file():
        raise SystemExit("Harbor prepare did not create /config/registry/passwd")
    os.chown(passwd, 10000, 10000)
    os.chmod(passwd, 0o640)
    rewrite_configs()
    install_runtime_paths()
    print("Harbor configuration rewritten for the combined image", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
