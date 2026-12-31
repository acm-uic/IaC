"""Read-only Azure Terraform 1.9.8 lock checks. Never log responses or exceptions."""

import base64
import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta
from email.utils import formatdate
from typing import NamedTuple

REPOSITORY = "acm-uic/IaC"
ENVIRONMENT = "azure-terraform-recovery"
ACCOUNT = "acmhybridstore.blob.core.windows.net"
CONTAINER = "acm-terraform-state"
WORKFLOWS = {
    "azure_terraform_plan.yml": ("pull_request", "Terraform PR Plan", "Terraform Plan"),
    "azure_terraform_apply.yml": ("push", "Terraform Apply", "Terraform Apply"),
}
INTERRUPTED = {"failure", "cancelled", "timed_out"}


class Writer(NamedTuple):
    latest_attempt: int
    step: str
    start: datetime
    end: datetime


class Lease(NamedTuple):
    lock_id: str
    etag: str
    metadata: str


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def command(*args):
    # Neither CLI errors nor their output are safe to forward to the runner.
    return subprocess.run(args, check=True, capture_output=True, timeout=20).stdout.strip()


def github(path):
    return json.loads(command("gh", "api", f"repos/{REPOSITORY}/{path}"))


def authorize():
    env = os.environ
    require(
        env["GITHUB_REPOSITORY"] == REPOSITORY
        and env["GITHUB_EVENT_NAME"] == "workflow_dispatch"
        and env["GITHUB_REF"] == "refs/heads/main"
        and env["GITHUB_REF_PROTECTED"] == "true"
        and env["GITHUB_RUN_ATTEMPT"] == "1",
        "Require a fresh dispatch from protected main.",
    )
    require(
        env["STACK"] in ("acm-general", "sysadmin-demo")
        and re.fullmatch(r"[1-9][0-9]{0,18}", env["OWNER_JOB_ID"])
        and re.fullmatch(r"[0-9a-f]{64}", env["FINGERPRINT"]),
        "Invalid inspection inputs.",
    )
    reviews = github(f"actions/runs/{env['GITHUB_RUN_ID']}/approvals")
    require(
        len(reviews) == 1
        and reviews[0]["state"] == "approved"
        and [e["name"] for e in reviews[0]["environments"]] == [ENVIRONMENT]
        and reviews[0]["user"]["id"] > 0
        and reviews[0]["user"]["id"] != int(env["GITHUB_ACTOR_ID"]),
        "Require independent environment approval.",
    )
    require(
        github("git/ref/heads/main")["object"]["sha"] == env["GITHUB_SHA"],
        "Main moved. Review again and dispatch a new inspection.",
    )


def check_writers(stack, job_id):
    # Include older attempts and pre-serialization workflows. Reject even queued
    # runs since the operator must keep CI drained after this job exits.
    for workflow in WORKFLOWS:
        for status in ("in_progress", "queued", "pending", "waiting", "requested"):
            runs = github(f"actions/workflows/{workflow}/runs?status={status}&per_page=1")
            require(
                runs["total_count"] == 0 and runs["workflow_runs"] == [],
                "Drain Azure Terraform runs before inspection.",
            )

    job = github(f"actions/jobs/{job_id}")
    run = github(f"actions/runs/{job['run_id']}")
    workflow = run["path"].removeprefix(".github/workflows/")
    event, name, step_name = WORKFLOWS[workflow]
    require(
        run["path"] == f".github/workflows/{workflow}"
        and run["event"] == event
        and (event != "push" or run["head_branch"] == "main")
        and run["status"] == "completed"
        and run["id"] == job["run_id"]
        and job["id"] == int(job_id)
        and job["name"] == f"{name} ({stack})"
        and job["status"] == "completed"
        and job["conclusion"] in INTERRUPTED,
        "Cannot confirm the original writer job.",
    )
    (step,) = [s for s in job["steps"] if s["name"] == step_name]
    require(
        step["status"] == "completed" and step["conclusion"] in INTERRUPTED,
        "Cannot confirm an interrupted Terraform step.",
    )
    return Writer(
        run["run_attempt"],
        step_name,
        datetime.fromisoformat(step["started_at"]),
        datetime.fromisoformat(step["completed_at"]),
    )


def properties(path, token, previous=None):
    headers = {
        "Authorization": f"Bearer {token}",
        "x-ms-version": "2023-11-03",
        "x-ms-date": formatdate(usegmt=True),
    }
    if previous:
        # Azure rejects a different lease or a changed blob with HTTP 412.
        headers["x-ms-lease-id"] = previous.lock_id
        headers["If-Match"] = previous.etag
    connection = http.client.HTTPSConnection(ACCOUNT, timeout=15)
    try:
        connection.request("HEAD", f"/{path}", headers=headers)
        response = connection.getresponse()
        require(response.status == 200, "Cannot confirm blob properties and lease.")
        return response.headers
    finally:
        connection.close()


def unique_fields(pairs):
    require(len(pairs) == len(dict(pairs)), "Ambiguous lock metadata.")
    return dict(pairs)


def check_lock(headers, path, fingerprint, writer):
    def single(name):
        (value,) = headers.get_all(name)
        return value

    require(
        single("x-ms-lease-status") == "locked"
        and single("x-ms-lease-state") == "leased"
        and single("x-ms-lease-duration") == "infinite",
        "Expected an active Terraform lease.",
    )
    etag = single("ETag")
    raw = single("x-ms-meta-terraformlockid")
    lock = json.loads(base64.b64decode(raw, validate=True), object_pairs_hook=unique_fields)
    require(
        re.fullmatch(r'"[0-9A-Fa-fx]+"', etag)
        and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", lock["ID"])
        and re.fullmatch(r"[^@\s]+@[^@\s]+", lock["Who"])
        and lock["Path"] == path
        and lock["Version"] == "1.9.8"
        and lock["Info"] == "",
        "Unexpected Terraform lock metadata.",
    )
    digest = hashlib.sha256(f"{lock['ID']}\n{lock['Who']}".encode()).hexdigest()
    require(digest == fingerprint, "Lock ID or owner mismatch.")
    created = datetime.fromisoformat(lock["Created"])
    # GitHub step timestamps have second precision. Apply can also run a plan.
    require(
        writer.start <= created < writer.end + timedelta(seconds=1)
        and (
            lock["Operation"] == "OperationTypePlan"
            or (writer.step == "Terraform Apply" and lock["Operation"] == "OperationTypeApply")
        ),
        "Lock does not match the Terraform step.",
    )
    return Lease(lock["ID"], etag, raw)


def inspect():
    stack = os.environ["STACK"]
    path = f"{CONTAINER}/{stack}.tfstateenv:prod"
    token = command(
        "az",
        "account",
        "get-access-token",
        "--resource",
        "https://storage.azure.com/",
        "--query",
        "accessToken",
        "--output",
        "tsv",
        "--only-show-errors",
    ).decode()
    job_id = os.environ["OWNER_JOB_ID"]
    fingerprint = os.environ["FINGERPRINT"]
    writer = check_writers(stack, job_id)
    lease = check_lock(properties(path, token), path, fingerprint, writer)
    time.sleep(15)
    authorize()
    require(check_writers(stack, job_id) == writer, "Writer changed during inspection.")
    current = check_lock(properties(path, token, lease), path, fingerprint, writer)
    require(current == lease, "Lease changed during inspection.")
    print("Both observations match. No state was retrieved or changed. Verify writer shutdown separately.")


def main(mode):
    try:
        authorize()
        if mode == "inspect":
            inspect()
        else:
            require(mode == "authorize", "Unknown operation.")
    except (
        OSError,
        http.client.HTTPException,
        subprocess.SubprocessError,
        RuntimeError,
        ValueError,
        TypeError,
        AttributeError,
        LookupError,
        OverflowError,
    ):
        # HTTP, CLI, JSON and date errors can contain credentials or lock data.
        raise SystemExit("Inspection stopped. Could not verify all evidence.") from None


if __name__ == "__main__":
    main(sys.argv[1])
