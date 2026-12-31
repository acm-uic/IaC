# Azure Terraform prod lock recovery

Use [Azure Terraform lock recovery (read-only)](workflows/azure_terraform_recovery.yml)
only for an interrupted CI writer in `acm-general` or `sysadmin-demo`.
**Leave the lock in place if you cannot prove who owns it and that the writer has stopped.**
A lock error can come from a later job that never acquired the lease.

[Terraform 1.9.8 records a user and host](https://github.com/hashicorp/terraform/blob/v1.9.8/internal/states/statemgr/locker.go),
without an authenticated GitHub job ID or a process heartbeat. A container hostname
can differ from the runner name. Age, unchanged properties and a completed Actions
run cannot rule out surviving processes or outside writers. The workflow checks
evidence only. It has no unlock operation.

## Before first use

- Configure the separate `azure-terraform-recovery` [environment](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)
  for the `main` **branch only**, with required infrastructure reviewers, no self-review
  and no admin bypass. Keep `main` protected. The job checks for independent approval
  before Azure login. An automatically created environment without reviewers will fail.
- Federate a dedicated Azure reader with the GitHub OIDC subject
  `repo:acm-uic/IaC:environment:azure-terraform-recovery`. Set the environment
  secret `AZURE_LOCK_READER_CLIENT_ID` and provide `AZURE_AD_TENANT_ID`.
  Restrict blob read access to the two paths below using a container-scoped role
  and path conditions. Grant no write, lease management or account key permissions.
  [Get Blob Properties](https://learn.microsoft.com/en-us/rest/api/storageservices/get-blob-properties)
  requires a permission that also allows reading content. Protect this identity accordingly.
  The workflow uses only HTTPS HEAD against storage. If the hosted runner lacks
  access, stop and escalate. Never substitute the apply identity.
- Check each stack's `backend.tf` and Terraform pin at the reviewed commit. Both use
  `acm-hybridcloud` / `acmhybridstore` / `acm-terraform-state`. Terraform 1.9.8
  [appends the workspace suffix](https://github.com/hashicorp/terraform/blob/v1.9.8/internal/backend/remote-state/azure/backend_state.go)
  to the configured key. Revisit the diagnostic if the configuration changes.

| Stack | Backend key | Prod blob |
| --- | --- | --- |
| acm-general | `acm-general.tfstate` | `acm-general.tfstateenv:prod` |
| sysadmin-demo | `sysadmin-demo.tfstate` | `sysadmin-demo.tfstateenv:prod` |

## Inspect one suspected lock

1. Obtain incident authorization and coordinate a freeze on merges, PR updates,
   retries, local Terraform and other writers. Drain both Azure workflows, including
   older runs and pending approvals. Let running jobs finish. Keep the freeze through
   recovery. The shared [queue](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency)
   covers participating jobs for one stack, ends when the job exits and holds up to
   100 pending jobs. Older workflow revisions and external clients can bypass it.
2. Privately match the exact lock ID, `Who`, creation time, operation and path
   to the original job attempt using trusted incident evidence and runner/container
   records. Confirm the process and its children have exited with the runner operator
   and rule out other writers with infrastructure owners. Stop on missing evidence,
   an unknown owner, a live writer or an inaccessible runner.
3. In a private interactive terminal, compute the fingerprint from the exact
   lowercase ID and case-sensitive `Who`. The separator is one LF, with no trailing
   newline. Keep raw values out of shell history, dispatch inputs, logs and tickets.

   ```sh
   python3 -c '
   from getpass import getpass
   from hashlib import sha256
   value = getpass("Lock ID: ") + "\n" + getpass("Who: ")
   print(sha256(value.encode()).hexdigest())'
   ```

4. Dispatch on current `main` with the stack, original numeric **job** ID, fingerprint
   and explicit confirmation. Have a second operator verify the evidence and
   approve this inspection. A rerun cannot reuse the approval.
5. Check that **both observations match** in the inspection step. A skipped job
   provides no evidence. The job checks for competing runs, verifies the interrupted
   job and step, and checks the lock twice at least 15 seconds apart. The second
   HEAD requires the same lease ID and ETag. On failure, changed evidence or a
   missing lease, stop. Investigate privately before any new request.

## Separate operator decision

A successful inspection grants no permission to unlock. Obtain separate explicit
approval for the exact Terraform command, stack, existing `prod` workspace, lock ID
and commit. Use a private, authorized Terraform 1.9.8 operator session with the
verified backend. Never create a workspace, download state or edit a blob.

Immediately before acting, recheck the freeze, jobs, runner processes and outside
writers. Privately repeat the conditional HEAD against the exact prod blob with
the approved lease ID and the ETag from your own fresh properties check. Revalidate
all ownership fields against the original evidence. Stop on any gap or mismatch.
Only the responsible operator may then use interactive
[`terraform force-unlock <exact-lock-id>`](https://developer.hashicorp.com/terraform/cli/commands/force-unlock)
with the approved ID. Keep tracing and recording off. Never bypass confirmation,
break a lease directly or disable Terraform locking.

Verify the lease cleared with a properties check. If the result is uncertain,
keep writers frozen and escalate. Review a fresh, locked plan for partial changes
before resuming applies. Never blindly retry a previous apply.

## Offline verification

With Python 3.11+ and PyYAML, run `python3 -B .github/scripts/azure_terraform_lock_test.py`.
The tests mock both CLIs and storage. Run `actionlint .github/workflows/azure_terraform_*.yml`
as well. [actionlint 1.7.12 lacks the GitHub queue schema](https://github.com/rhysd/actionlint/issues/657).
