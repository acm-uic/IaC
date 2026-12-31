#!/usr/bin/env python3
"""Start one Harbor process with only that service's environment."""

from __future__ import annotations

import os
import sys
from pathlib import Path

SERVICES = {
    "core": {
        "env_file": "/config/core/env",
        "user": "harbor",
        "home": "/home/harbor",
        "workdir": "/harbor",
        "cert": True,
        "argv": ["/harbor/harbor_core"],
    },
    "jobservice": {
        "env_file": "/config/jobservice/env",
        "user": "harbor",
        "home": "/home/harbor",
        "workdir": "/harbor",
        "cert": True,
        "argv": ["/harbor/harbor_jobservice", "-c", "/etc/jobservice/config.yml"],
    },
    "registry": {
        "env_file": "/config/registry/env",
        "user": "harbor",
        "home": "/home/harbor",
        "workdir": "/",
        "cert": True,
        "argv": ["/usr/bin/registry_DO_NOT_USE_GC", "serve", "/etc/registry/config.yml"],
    },
    "registryctl": {
        "env_file": "/config/registryctl/env",
        "user": "harbor",
        "home": "/home/harbor",
        "workdir": "/",
        "cert": True,
        "argv": ["/home/harbor/harbor_registryctl", "-c", "/etc/registryctl/config.yml"],
    },
    "portal": {
        "env_file": None,
        "user": "root",
        "home": "/home/nginx",
        "workdir": "/",
        "cert": False,
        "argv": ["/usr/sbin/nginx", "-c", "/etc/harbor/portal/nginx.conf", "-g", "daemon off;"],
    },
    "nginx": {
        "env_file": None,
        "user": "root",
        "home": "/home/nginx",
        "workdir": "/",
        "cert": False,
        "argv": ["/usr/sbin/nginx", "-c", "/etc/harbor/proxy/nginx.conf", "-g", "daemon off;"],
    },
    "trivy": {
        "env_file": "/config/trivy-adapter/env",
        "user": "scanner",
        "home": "/home/scanner",
        "workdir": "/home/scanner",
        "cert": True,
        "argv": ["/home/scanner/bin/scanner-trivy"],
    },
}


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise SystemExit(f"invalid environment assignment in {path}")
        key, value = line.split("=", 1)
        if not key or not key.replace("_", "").isalnum() or key[0].isdigit():
            raise SystemExit(f"invalid environment key {key!r} in {path}")
        values[key] = value
    return values


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in SERVICES:
        raise SystemExit("usage: run_service.py <service>")

    spec = SERVICES[sys.argv[1]]
    if spec["cert"]:
        rc = os.spawnv(os.P_WAIT, "/harbor/install_cert.sh", ["/harbor/install_cert.sh"])
        if rc != 0:
            raise SystemExit(f"install_cert.sh failed with status {rc}")

    env = {
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "HOME": spec["home"],
        "USER": spec["user"],
        "LOGNAME": spec["user"],
        "LANG": "en_US.UTF-8",
    }
    if spec["env_file"]:
        env_path = Path(spec["env_file"])
        if not env_path.is_file():
            raise SystemExit(f"missing environment file {env_path}")
        env.update(load_env_file(env_path))

    os.chdir(spec["workdir"])
    # nginx must start as root so it can reopen /dev/stdout under s6; workers
    # then drop to the nginx account from the user directive in nginx.conf.
    if spec["user"] == "root":
        argv = list(spec["argv"])
    else:
        argv = ["/command/s6-setuidgid", spec["user"], *spec["argv"]]
    os.execve(argv[0], argv, env)
    return 1


if __name__ == "__main__":
    sys.exit(main())
