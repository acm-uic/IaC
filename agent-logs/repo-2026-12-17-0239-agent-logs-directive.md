# repo: add agent-logs directive

- Time: 2026-12-17 02:39 UTC
- Stack: repo (root files only)

## Request

Create an `agent-logs/` folder. Add a directive to `AGENTS.md` that every finalized agent action is documented there in a markdown file named with stack, date, and time.

## Files changed

- `agent-logs/` created, with `agent-logs/.gitkeep` so git tracks the empty folder.
- `AGENTS.md` §7: added the logging directive, the filename convention `<stack>-<YYYY-MM-DD>-<HHMM>-<slug>.md`, required contents, and the rule for which actions are logged.
- `agent-logs/repo-2026-12-17-0239-agent-logs-directive.md`: this file.

## Commands run

- `mkdir -p agent-logs && touch agent-logs/.gitkeep && date -u +%Y-%m-%d_%H%M && ls -la agent-logs && git status --short`: folder created, timestamp `2026-12-17_0239`. `git status` showed `shell.nix` modified and `AGENTS.md` and `agent-logs/` untracked.
- Edit of AGENTS.md §7 applied; the tool echoed the resulting lines 139-147, which match the request.

## Not verified

- No markdown linter or renderer was run. The directive was checked by reading the edited lines back from the tool output only.
- Earlier actions in this session (creating AGENTS.md, rewriting `shell.nix`) happened before this directive existed and have no log entries here.

## Follow-up

- Commit only when the user asks, per the directive.
