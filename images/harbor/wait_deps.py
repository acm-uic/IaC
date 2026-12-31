#!/usr/bin/env python3
"""Wait until PostgreSQL and Valkey accept TCP connections."""

from __future__ import annotations

import os
import socket
import sys
import time


def require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"missing required environment variable {name}")
    return value


def split_host_port(value: str, default_port: int) -> tuple[str, int]:
    if value.startswith("["):
        host, _, rest = value[1:].partition("]")
        if rest.startswith(":"):
            return host, int(rest[1:])
        return host, default_port
    if value.count(":") == 1:
        host, port = value.split(":")
        return host, int(port)
    return value, default_port


def wait_for(name: str, host: str, port: int) -> None:
    delay = 1.0
    while True:
        try:
            with socket.create_connection((host, port), timeout=3):
                print(f"{name} is accepting connections on {host}:{port}", flush=True)
                return
        except OSError as exc:
            print(f"waiting for {name} at {host}:{port}: {exc}", flush=True)
            time.sleep(delay)
            delay = min(delay * 1.5, 10.0)


def main() -> int:
    db_host = require_env("HARBOR_DB_HOST")
    db_port = int(os.environ.get("HARBOR_DB_PORT", "5432"))
    redis_host, redis_port = split_host_port(require_env("HARBOR_REDIS_HOST"), 6379)
    wait_for("PostgreSQL", db_host, db_port)
    wait_for("Valkey", redis_host, redis_port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
