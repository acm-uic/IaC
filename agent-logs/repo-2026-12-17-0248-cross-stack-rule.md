# repo: add cross-stack approval rule

- Time: 2026-12-17 02:48 UTC
- Stack: repo (root files only)

## Request

Add a rule to AGENTS.md that an agent may not operate on a different stack than its working directory without user approval. An agent in `nerv/` may not edit Kubernetes YAML. The agent may ask for permission, giving its reasoning. It proceeds only if the user approves.

## Files changed

- `AGENTS.md` §2 item 11 "Stay in your stack": defines a stack, gives the nerv and Kubernetes examples, requires a stop-and-ask with the files, change, and reason, and makes approval specific to that change.
- `AGENTS.md` §9: added "Any change outside the working directory's stack (§2 item 11)".
- `agent-logs/repo-2026-12-17-0248-cross-stack-rule.md`: this file.

## Commands run

- `grep -n` on AGENTS.md to confirm §2 item 10 and the §9 list before editing.
- Edit applied to §2 and §9. The tool echoed the new lines 44-45 and 166-167, which match the request.

## Not verified

- No markdown renderer or linter was run.
- The rule is text only. No tooling enforces it, so compliance relies on the agent reading AGENTS.md.

## Follow-up

- Commit only when the user asks.
