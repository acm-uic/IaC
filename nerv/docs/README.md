# nerv cluster notes

Design context for the `nerv` Slurm cluster. Nothing here is deployed by this
directory; it is documentation that the pull requests in this repository refer
to.

- `NERV-BASELINE.md`: measured state of the cluster, the root causes behind the
  container, identity and storage failures, and a plan ordered by blast radius.
  Findings are tagged `[V]` verified, `[R]` read from this repository, `[E]`
  arithmetic estimate, `[?]` unknown with the test that settles it.
- `MODEL-STACK-PROPOSAL.md`: what fits on a 20 GiB Ada card, a vendor-neutral
  model profile schema, and the serving stack those constraints imply.
- `model-profile.schema.json`, `model-profile.example.json`: the schema and one
  worked example.
- `validate_profile.py`: standard-library validator, because the image ships
  Python 3.9 with no `pip`.

People are referred to by role, not by name. Addresses that appear are cluster
hostnames. Nothing in this directory is authoritative for credentials.

## Plain-language glossary

Written for readers who do not live in this stack. Each line names the category
first, then the term, then the abbreviation, so the abbreviation can still be
grepped for once its meaning is known.

- **Job scheduler (Slurm)**: the queue that decides which machine runs a job and
  what hardware it may use. `squeue` lists what is running, `srun` runs one
  command under the scheduler.
- **Operating-system image (built with bootc from a Containerfile recipe)**: the
  disk contents every node boots from. `/usr` is read-only and reconciled from
  the image, so software is added when the image is built, not by installing on
  a running node.
- **Configuration directory supplied by the image (`/etc`)**: what lives here
  comes from the operating-system image. A file that exists only because
  something created it while the node was running is therefore not part of the
  image, and it is not a reliable place to keep state.
- **Persistent node-local disk (`/var`)**: the one place a node keeps its own
  writable state across reboots, and the reason model files live in
  `/var/lib/llm` rather than in a home directory.
- **Container runtime (Apptainer, formerly Singularity)**: the tool that runs
  container image files (`.sif`) as an ordinary user on a shared cluster, with no
  daemon and no administrator rights.
- **Non-setuid runtime**: an Apptainer build without the `setuid` helper, so no
  root-owned binary is involved; it relies on kernel user namespaces instead.
- **User namespaces**: the kernel feature that lets an unprivileged user hold a
  private view of user IDs. `unshare -Ur` is the one-line test.
- **Device discovery (CDI, Container Device Interface)**: the YAML file that
  tells a container runtime which accelerators exist and how to expose them.
  NVIDIA's toolkit writes it; a runtime reads it only when a device is requested
  explicitly (`apptainer exec --device`). The older `--nv` flag uses a library
  list instead and never reads a spec.
- **Exact package version (`NEVRA`: name-epoch:version-release.architecture)**:
  the fully qualified package identifier, e.g. `apptainer-1.5.5-1.el9`.
- **Community add-on repository (EPEL)**: the extra package source where
  Apptainer lives on this distribution. It deletes superseded builds, so a pin
  eventually stops resolving.
- **Shared network home directory (NFS)**: storage served by a separate file
  server over the network. Fine for small files, slow for large sequential
  reads, and not a good place for a container cache.
- **Canary**: a small, reversible test on one machine before rolling the change
  out to the rest.
