# Harbor on the ROSE Data Server

Ansible playbook that runs Harbor, PostgreSQL, and Valkey as three plain RouterOS `/container` entries on the ROSE. It does not use `/app`. Changing `/app` YAML deletes application data.

The playbook lives at `mikrotik/ansible/playbooks/rose-harbor/`. Production apply is a manual dispatch of `.github/workflows/rose-harbor.yml` behind the `prod` environment. Pull requests run `ansible-playbook --check --diff` and do not change the device.

Do not apply this playbook until container mode is enabled on the ROSE, the RAID array is formatted as Btrfs, and the management address, API user, and Harbor listen address are known.

## What it manages

| Container | Image | Data mount |
| --- | --- | --- |
| `harbor` | `ghcr.io/acm-uic/harbor` (tag in `group_vars/all.yml`) | `/data` |
| `harbor-postgres` | `docker.io/library/postgres:18.7` | `/var/lib/postgresql` |
| `harbor-valkey` | `docker.io/valkey/valkey:9.0.9` | `/data` |

All three set `restart-policy=on-failure` and `start-on-boot=yes`. PostgreSQL sets `shm-size=1G` and `stop-time=60s`. Harbor has a health check on `/api/v2.0/health`.

Each container has its own veth on the `harbor` bridge (`172.31.80.0/24`). The firewall forwards only TCP 80 and 443 to Harbor (`8080` and `8443` in the container) and drops other traffic to the bridge.

Passwords and the Azure DNS credential are files under the data subvolume `secrets/` directory, mounted read-only at `/run/secrets`. Ansible writes those files from GitHub secrets with `no_log: true`. They are not stored in `/container/envs`.

| File | Used by |
| --- | --- |
| `harbor-admin-password` | Harbor `HARBOR_ADMIN_PASSWORD_FILE` |
| `harbor-db-password` | Harbor `HARBOR_DB_PASSWORD_FILE` |
| `postgres-password` | PostgreSQL `POSTGRES_PASSWORD_FILE` |
| `valkey-password` | Harbor `HARBOR_REDIS_PASSWORD_FILE` |
| `valkey.conf` | Valkey `requirepass` |
| `azure-dns.json` | Let's Encrypt Azure DNS, once the Harbor image includes `lego` |

The current combined image does not bundle `lego`. The playbook still mounts `azure-dns.json` so certificate automation can use it later. Until TLS files exist, Harbor serves HTTP on container port 8080.

## AD CA mount

Harbor's OpenTofu provider cannot upload the Active Directory CA. The intended mount is:

- source in git: `mikrotik/terraform/stacks/harbor/certs/ad-ca.crt`
- destination in the Harbor container: `/etc/harbor/ssl/ad-ca/ca.crt`

That certificate file is not on this branch. This playbook does not invent it. When the file is present, the playbook copies it to the data subvolume and mounts the directory at `/etc/harbor/ssl/ad-ca`. Until then, add the certificate in the later Harbor config task and re-run this playbook.

## Required settings

Set these GitHub repository variables and secrets before a check or apply. Apply reads the same names from the `prod` environment when they are defined there.

Variables:

- `ROSE_HOST` — ROSE API address
- `HARBOR_LISTEN_ADDRESS` — address that receives TCP 80 and 443
- `HARBOR_BTRFS_FS` — Btrfs filesystem label
- `HARBOR_BTRFS_MOUNT` — filesystem mount name under `/file`

Secrets:

- `ROSE_API_USERNAME`, `ROSE_API_PASSWORD` — dedicated API user
- `HARBOR_ADMIN_PASSWORD`, `HARBOR_DB_PASSWORD`, `HARBOR_REDIS_PASSWORD`
- `HARBOR_AZURE_DNS_CLIENT_ID`, `HARBOR_AZURE_DNS_CLIENT_SECRET`, `HARBOR_AZURE_DNS_TENANT_ID`, `HARBOR_AZURE_DNS_SUBSCRIPTION_ID`, `HARBOR_AZURE_DNS_RESOURCE_GROUP`

The API user needs API, read, write, and test policies, plus permission to manage containers, disks, and firewall rules. Prefer API TLS on port 8729 with certificate validation.

## Check and apply

From this directory, after installing the pinned Ansible from `requirements.txt` and `requirements.yml`:

```bash
ansible-playbook site.yml --check --diff
ansible-playbook site.yml
```

`--check --diff` still talks to the ROSE. It does not stop containers, dump the database, or take a snapshot.

The first on-device run should confirm file ownership on the mounts, pulls from GHCR and Docker Hub, and that a changed `remote-image` is accepted.

## Upgrades

An upgrade is a pull request that bumps an image tag in `group_vars/all.yml`.

On apply, when a running container's image differs from the vars, the playbook:

1. Stops Harbor.
2. Dumps PostgreSQL to `backups/pre-upgrade.dump` on the shared data subvolume.
3. Stops Valkey and PostgreSQL.
4. Takes a read-only Btrfs snapshot of the `harbor-data` subvolume.
5. Updates the container images, starts the databases, starts Harbor, and waits for health.

Keep PostgreSQL and Valkey on the same major version for this path. A PostgreSQL major bump is refused; use the procedure below.

## Rollback

Harbor migrates its database on upgrade, so rolling back means restoring data and the previous tags together.

1. Stop `harbor`, then `harbor-valkey`, then `harbor-postgres`.
2. Restore the pre-upgrade snapshot of `harbor-data`. On RouterOS this is a Btrfs subvolume restore: keep the snapshot, replace the live subvolume from that snapshot, and remount `harbor-data`. Confirm the snapshot name with `/disk/btrfs/subvolume/print`.
3. Revert the image tags in `group_vars/all.yml` to the versions that produced the snapshot.
4. Apply the playbook so the containers start on the restored data.
5. Check `/api/v2.0/health` and a pull of a known artifact.

Do not start the new Harbor image against a restored older database, and do not start the old Harbor image against a migrated database.

## PostgreSQL major upgrades

PostgreSQL does not reuse a data directory across major versions. Dump and restore:

1. Stop Harbor. Leave PostgreSQL running.
2. Dump every Harbor database, including `registry`, with `pg_dump` from the `harbor-postgres` container onto `backups/`.
3. Stop Valkey and PostgreSQL. Snapshot `harbor-data`. Copy the dump off the ROSE.
4. Move the old PostgreSQL data directory aside. Do not point the new major version at the old directory.
5. Set `postgres_image` to the new major's pinned patch tag. Apply the playbook so the new PostgreSQL initializes an empty data directory.
6. Restore the dump with `pg_restore` or `psql`.
7. Start Harbor and wait for health.
8. Keep the snapshot and the off-device dump until the new major has run cleanly.

## Off-device backups

The ROSE snapshots and dumps stay on the same array as the live data. Copy them off the device on a schedule.

1. Stop Harbor, dump PostgreSQL, stop the databases, and snapshot `harbor-data`, or use the dump and snapshot from the last upgrade.
2. Send the snapshot with `/disk/btrfs/transfer` to another Btrfs host, or copy `backups/pre-upgrade.dump` and a snapshot export to storage that is not the ROSE.
3. Start the databases and Harbor again if they were stopped for a consistent copy.
4. Keep enough copies to cover a failed upgrade and a disk loss. Test a restore onto a spare dataset before relying on the schedule.

A scheduled copy is an operator job. This playbook does not start that schedule, and merging it does not apply anything to the ROSE.

## Out of scope

This directory does not publish the Harbor image, add DNS, or configure Harbor projects and AD login. Those are later tasks.
