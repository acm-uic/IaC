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
