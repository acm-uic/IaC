"""Offline only. Substitute both CLIs, Azure HTTPS and the recheck delay."""

import base64
import hashlib
import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch

import azure_terraform_lock as recovery
import yaml


class WorkflowTests(unittest.TestCase):
    def test_prod_queues_and_dispatch(self):
        workflows = Path(__file__).resolve().parents[1] / "workflows"
        for operation in ("plan", "apply", "recovery"):
            workflow = yaml.load(
                (workflows / f"azure_terraform_{operation}.yml").read_text(), Loader=yaml.BaseLoader
            )
            (job,) = workflow["jobs"].values()
            if operation == "recovery":
                self.assertEqual(list(workflow["on"]), ["workflow_dispatch"])
                inputs = workflow["on"]["workflow_dispatch"]["inputs"]
                self.assertEqual(inputs["confirm"]["default"], "false")
                self.assertIn("inputs.confirm", job["if"])
                self.assertEqual(job["environment"], recovery.ENVIRONMENT)
                self.assertEqual(
                    job["permissions"], {"contents": "read", "actions": "read", "id-token": "write"}
                )
                for step in job["steps"]:
                    if "uses" in step:
                        self.assertRegex(step["uses"], r"@[a-f0-9]{40}$")
                stacks = inputs["stack"]["options"]
                source = "inputs"
            else:
                self.assertEqual(job["env"]["TF_WORKSPACE"], "prod")
                self.assertEqual(job["strategy"]["fail-fast"], "false")
                stacks = job["strategy"]["matrix"]["stack"]
                source = "matrix"
            self.assertEqual(stacks, ["acm-general", "sysadmin-demo"])
            self.assertEqual(
                job["concurrency"],
                {
                    "group": "azure-terraform-${{ " + source + ".stack }}-prod",
                    "cancel-in-progress": "false",
                    "queue": "max",
                },
            )


class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.lock = {
            "ID": "12345678-abcd-1234-abcd-123456789abc",
            "Who": "test@container",
            "Operation": "OperationTypeApply",
            "Version": "1.9.8",
            "Info": "",
            "Path": "acm-terraform-state/acm-general.tfstateenv:prod",
            "Created": "2026-01-01T12:00:30.123456789Z",
        }
        fingerprint = hashlib.sha256((self.lock["ID"] + "\n" + self.lock["Who"]).encode()).hexdigest()
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "GITHUB_REPOSITORY": "acm-uic/IaC",
                    "GITHUB_EVENT_NAME": "workflow_dispatch",
                    "GITHUB_REF": "refs/heads/main",
                    "GITHUB_REF_PROTECTED": "true",
                    "GITHUB_SHA": "commit",
                    "GITHUB_RUN_ATTEMPT": "1",
                    "GITHUB_RUN_ID": "5",
                    "GITHUB_ACTOR_ID": "7",
                    "STACK": "acm-general",
                    "OWNER_JOB_ID": "42",
                    "FINGERPRINT": fingerprint,
                },
                clear=True,
            )
        )
        self.reviews = [
            {"state": "approved", "user": {"id": 8}, "environments": [{"name": "azure-terraform-recovery"}]}
        ]
        self.run_data = {
            "id": 11,
            "path": ".github/workflows/azure_terraform_apply.yml",
            "event": "push",
            "head_branch": "main",
            "status": "completed",
            "run_attempt": 2,
        }
        self.job = {
            "id": 42,
            "run_id": 11,
            "name": "Terraform Apply (acm-general)",
            "status": "completed",
            "conclusion": "cancelled",
            "steps": [
                {
                    "name": "Terraform Apply",
                    "status": "completed",
                    "conclusion": "cancelled",
                    "started_at": "2026-01-01T12:00:00Z",
                    "completed_at": "2026-01-01T12:01:00Z",
                }
            ],
        }
        self.active = None
        self.cli = self.enterContext(patch.object(recovery, "command", side_effect=self.command))
        self.sleep = self.enterContext(patch.object(recovery.time, "sleep"))
        self.https = self.enterContext(patch.object(recovery.http.client, "HTTPSConnection"))
        self.client = self.https.return_value
        self.client.getresponse.side_effect = self.response
        self.read_body = Mock()
        self.status = 200
        self.etag = '"0xA1"'

    def command(self, *args):
        if args[:3] == ("az", "account", "get-access-token"):
            return b"test-credential"
        self.assertEqual(args[:2], ("gh", "api"))
        path = args[2].removeprefix("repos/acm-uic/IaC/")
        if path.startswith("actions/workflows/"):
            active = self.active and self.active in path
            return json.dumps({"total_count": int(bool(active)), "workflow_runs": [{}] if active else []})
        return json.dumps(
            {
                "actions/runs/5/approvals": self.reviews,
                "git/ref/heads/main": {"object": {"sha": "commit"}},
                "actions/jobs/42": self.job,
                "actions/runs/11": self.run_data,
            }[path]
        )

    def response(self):
        headers = Message()
        headers["ETag"] = self.etag
        headers["x-ms-lease-status"] = "locked"
        headers["x-ms-lease-state"] = "leased"
        headers["x-ms-lease-duration"] = "infinite"
        headers["x-ms-meta-terraformlockid"] = base64.b64encode(json.dumps(self.lock).encode()).decode()
        return Mock(status=self.status, headers=headers, read=self.read_body)

    def inspect(self, *, success=False):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            if success:
                recovery.main("inspect")
            else:
                with self.assertRaises(SystemExit) as stopped:
                    recovery.main("inspect")
                output.write(str(stopped.exception))
        for private in ("test-credential", self.lock["ID"], self.lock["Who"], self.lock["Path"]):
            self.assertNotIn(private, output.getvalue())

    def test_apply_checks_exact_prod_lease_without_reading_body(self):
        self.inspect(success=True)
        self.sleep.assert_called_once()
        self.read_body.assert_not_called()
        self.https.assert_called_with("acmhybridstore.blob.core.windows.net", timeout=15)
        first, second = self.client.request.call_args_list
        for call in (first, second):
            self.assertEqual(call.args, ("HEAD", "/acm-terraform-state/acm-general.tfstateenv:prod"))
        self.assertEqual(second.kwargs["headers"]["x-ms-lease-id"], self.lock["ID"])
        self.assertEqual(second.kwargs["headers"]["If-Match"], self.etag)

    def test_plan_on_other_stack(self):
        os.environ["STACK"] = "sysadmin-demo"
        self.run_data.update(path=".github/workflows/azure_terraform_plan.yml", event="pull_request")
        self.job["name"] = "Terraform PR Plan (sysadmin-demo)"
        self.job["steps"][0]["name"] = "Terraform Plan"
        self.lock["Path"] = "acm-terraform-state/sysadmin-demo.tfstateenv:prod"
        self.inspect()  # An apply lock cannot belong to a plan job.
        self.lock["Operation"] = "OperationTypePlan"
        self.inspect(success=True)

    def test_invalid_dispatch_never_contacts_azure(self):
        for key, value in (
            ("STACK", "../other"),
            ("GITHUB_REF", "refs/tags/main"),
            ("GITHUB_REF_PROTECTED", "false"),
            ("GITHUB_RUN_ATTEMPT", "2"),
            ("GITHUB_SHA", ""),
            ("GITHUB_EVENT_NAME", "push"),
            ("GITHUB_REPOSITORY", "fork/IaC"),
            ("FINGERPRINT", self.lock["ID"]),
            ("OWNER_JOB_ID", "42\n"),
        ):
            with self.subTest(key=key), patch.dict(os.environ, {key: value}):
                self.inspect()
        self.https.assert_not_called()

    def test_missing_self_or_ambiguous_review(self):
        for reviews in (
            [],
            self.reviews * 2,
            [dict(self.reviews[0], user={"id": 7})],
            [dict(self.reviews[0], state="rejected")],
            [dict(self.reviews[0], environments=[])],
        ):
            with patch.object(self, "reviews", reviews):
                self.inspect()
        self.https.assert_not_called()

    def test_wrong_or_active_writer(self):
        for obj, changes in (
            (self.job, {"name": "Terraform Apply (sysadmin-demo)"}),
            (self.job, {"steps": []}),
            (self.job, {"conclusion": "success"}),
            (self.run_data, {"status": "in_progress"}),
            (self.run_data, {"head_branch": "other"}),
            (self.run_data, {"path": "other.yml"}),
        ):
            with patch.dict(obj, changes):
                self.inspect()
        self.active = "azure_terraform_apply.yml/runs?status=queued"
        self.inspect()
        self.https.assert_not_called()

    def test_wrong_lock(self):
        for key, value in (
            ("Path", "acm-terraform-state/acm-general.tfstateenv:test"),
            ("Version", "1.9.7"),
            ("Operation", "init"),
            ("Created", "2025-12-01T12:00:00Z"),
            ("Who", "other@host"),
            ("ID", "12345678-abcd-1234-abcd-123456789abd"),
            ("ID", "invalid"),
        ):
            with self.subTest(key=key), patch.dict(self.lock, {key: value}):
                self.inspect()
        self.sleep.assert_not_called()

    def test_lease_and_metadata_errors(self):
        for key, value in (
            ("x-ms-lease-state", "breaking"),
            ("x-ms-lease-duration", "fixed"),
            ("x-ms-lease-status", "unlocked"),
            ("x-ms-meta-terraformlockid", "???"),
            ("x-ms-meta-terraformlockid", base64.b64encode(b'{"ID":0,"ID":1}').decode()),
        ):
            response = self.response()
            response.headers.replace_header(key, value)
            self.client.getresponse.side_effect = [response]
            self.inspect()
        self.sleep.assert_not_called()

    def test_conditions_change_before_recheck(self):
        for target, key, value in (
            (vars(self), "active", "azure_terraform_plan.yml/runs?status=in_progress"),
            (vars(self), "status", 412),
            (vars(self), "etag", '"0xA2"'),
            (vars(self), "reviews", []),
            (self.run_data, "run_attempt", 3),
            (self.lock, "Created", "2026-01-01T12:00:31Z"),
        ):
            with self.subTest(key=key), patch.dict(target):
                self.sleep.side_effect = lambda _, t=target, k=key, v=value: t.update({k: v})
                self.inspect()
                self.sleep.assert_called_once()
                self.sleep.reset_mock()

    def test_api_errors_are_private(self):
        self.cli.side_effect = RuntimeError("test-credential")
        self.inspect()
        self.https.assert_not_called()

    def test_azure_errors_are_private_and_never_follow_redirects(self):
        self.status = 302
        self.inspect()
        self.https.assert_called_once()
        self.client.getresponse.side_effect = OSError("test-credential")
        self.inspect()
        self.read_body.assert_not_called()
        self.sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
