"""Exercise admission with server dry runs. Requires kubectl, OpenSSL and PyYAML."""

import argparse
import base64
import copy
import json
from pathlib import Path
import subprocess

import yaml


HERE = Path(__file__).resolve().parent
UMAPYOI = HERE.parents[1]


def check(context, label, resource, denied_by=None):
    # Use generateName so existing certificates are never updated or replaced.
    obj = copy.deepcopy(resource)
    obj["metadata"].pop("name", None)
    obj["metadata"]["generateName"] = "internal-ca-check-"
    result = subprocess.run(
        ["kubectl", "--context", context, "create", "--dry-run=server", "-f", "-"],
        input=json.dumps(obj), text=True, capture_output=True,
    )
    if denied_by:
        # An RBAC error, broken webhook or malformed fixture is not a passing denial.
        policy = f"internal-ca-{denied_by}.umapyoi.acmuic.org"
        if not result.returncode or policy not in result.stderr or "denied request" not in result.stderr:
            raise SystemExit(f"{label}: expected denial by {policy}. Check policy, fixture and permissions.")
    elif result.returncode:
        raise SystemExit(f"{label}: expected admission. Check API access, webhook and namespace.")
    print(f"PASS {label}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", required=True)
    context = parser.parse_args().context
    canary = yaml.safe_load((HERE / "canary.yaml").read_text())
    check(context, "allow canary", canary)
    wrong_ns = copy.deepcopy(canary)
    wrong_ns["metadata"]["namespace"] = "pki-client"
    check(context, "deny same DNS from client namespace", wrong_ns, "certificates")

    for label, changes in {
        "foreign service": {"dnsNames": ["echo.pki-client.svc.cluster.local"]},
        "wildcard": {"dnsNames": ["*.pki-canary.svc.cluster.local"]},
        "extra SAN": {"dnsNames": [*canary["spec"]["dnsNames"], "unrelated.example"]},
        "CN": {"commonName": "unrelated.example"},
        "IP": {"ipAddresses": ["192.0.2.1"]},
        "URI": {"uris": ["spiffe://example.org/other"]},
        "email": {"emailAddresses": ["other@example.org"]},
        "CA": {"isCA": True},
        "signing usages": {"usages": ["cert sign", "crl sign"]},
        "client authentication": {"usages": ["digital signature", "client auth"]},
        "long lifetime": {"duration": "2160h"},
        "key reuse": {"privateKey": {"rotationPolicy": "Never"}},
    }.items():
        cert = copy.deepcopy(canary)
        cert["spec"].update(changes)
        check(context, f"deny {label}", cert, "certificates")

    # Submit a real, self-contained CSR with forged provenance. Discard the key.
    csr = subprocess.run(
        ["openssl", "req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
         "-nodes", "-keyout", "/dev/null", "-subj", "/", "-addext", "subjectAltName=DNS:unrelated.example"],
        check=True, capture_output=True,
    ).stdout
    request = base64.b64encode(csr).decode()
    direct = {
        "apiVersion": "cert-manager.io/v1", "kind": "CertificateRequest",
        "metadata": {"namespace": "pki-canary", "ownerReferences": [{
            "apiVersion": "cert-manager.io/v1", "kind": "Certificate", "name": "echo",
            "uid": "00000000-0000-0000-0000-000000000001", "controller": True,
        }]},
        "spec": {"request": request, "issuerRef": canary["spec"]["issuerRef"],
                 "duration": "720h", "usages": canary["spec"]["usages"],
                 "username": "system:serviceaccount:cert-manager:cert-manager"},
    }
    check(context, "deny direct CertificateRequest", direct, "requests")
    native = {
        "apiVersion": "certificates.k8s.io/v1", "kind": "CertificateSigningRequest",
        "metadata": {},
        "spec": {"request": request, "usages": canary["spec"]["usages"],
                 "signerName": "clusterissuers.cert-manager.io/umapyoi-internal-ca"},
    }
    check(context, "deny Kubernetes CSR", native, "csrs")

    for path in ("argocd/tls.yaml", "shared-gateways/certificate.yaml", "workload-identity/issuer-tls.yaml"):
        docs = yaml.safe_load_all((UMAPYOI / path).read_text())
        cert = next(doc for doc in docs if doc and doc["kind"] == "Certificate")
        check(context, f"allow {path}", cert)


if __name__ == "__main__":
    main()
