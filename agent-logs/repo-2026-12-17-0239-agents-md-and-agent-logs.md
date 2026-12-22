# repo: AGENTS.md and agent logging policy

## 2026-12-17 02:39 UTC: add agent-logs directive

- Request: create an `agent-logs/` folder and a directive in AGENTS.md requiring a log for every finalized agent action, named by stack, date, and time.
- Files changed:
  - `agent-logs/` created with `agent-logs/.gitkeep` (removed in the 02:54 section).
  - `AGENTS.md` §7: logging directive, filename convention, required contents, and which actions are logged.
- Commands run:
  - `mkdir -p agent-logs && touch agent-logs/.gitkeep && date -u +%Y-%m-%d_%H%M`: `2026-12-17_0239`.
  - Edit of AGENTS.md §7 applied; the tool echoed lines 139-147, which match the request.
- Not verified: no markdown linter or renderer was run.
- Follow-up: none.

## 2026-12-17 time not measured: add cross-stack approval rule

- Note: this section was written without `date -u`, so its time is unknown.
- Request: an agent may not operate outside its working directory's stack without user approval. An agent in `nerv/` may not edit Kubernetes YAML. The agent may ask, giving its reasoning, and proceeds only if the user approves.
- Files changed:
  - `AGENTS.md` §2 item 11 "Stay in your stack": defines a stack, gives examples, requires a stop-and-ask naming the files, change, and reason, and scopes approval to that change.
  - `AGENTS.md` §9: added "Any change outside the working directory's stack (§2 item 11)".
- Commands run: `grep -n` on AGENTS.md before editing; edits applied; the echoed lines 44-45 and 166-167 match the request.
- Not verified: no markdown renderer or linter was run. The rule is text only; no tooling enforces it.

## 2026-12-17 02:54 UTC: revise logging rule to task groups; consolidate logs; update PR #273

- Request: change the logging rule so agents log logical tasks or task groups rather than each request; prefer reusing an existing file; rebuild the current logs in that pattern; update PR #273 with the changes.
- Files changed:
  - `AGENTS.md` §7: replaced the per-action rule with a task-group rule and a reuse rule. Entries are sectioned by UTC date and time.
  - `agent-logs/repo-2026-12-17-0239-agent-logs-directive.md`: renamed to this file. Absorbed the cross-stack section from `repo-2026-12-17-0248-cross-stack-rule.md`.
  - `agent-logs/repo-2026-12-17-0248-cross-stack-rule.md`: removed (merged above).
  - `agent-logs/repo-2026-12-17-0249-shell-nix-tooling.md`: kept, rewritten into the sectioned format. Content unchanged.
  - `agent-logs/repo-2026-12-17-0250-pr-273-created.md`: renamed to `repo-2026-12-17-0250-pr-273.md`. Absorbed the rebase and the 0301 attempt.
  - `agent-logs/repo-2026-12-17-0250-pr-273-rebase-onto-origin-main.md` and `agent-logs/repo-2026-12-17-0301-commit-push-pr-attempt.md`: removed (merged into the PR entry).
  - `agent-logs/.gitkeep`: removed, since the folder now has entries.
- Commands run:
  - `date -u`: `2026-12-17 02:54 UTC`.
  - `grep -n` on AGENTS.md for log references: only §7 matched.
  - `ls agent-logs`: six files before the change.
- Not verified: no markdown linter was run. CI on PR #273 was not checked.
- Follow-up: local `main` is still one commit ahead of `origin/main` (see the PR entry).
