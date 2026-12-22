# Plans

| Plan | Scope | Status |
| --- | --- | --- |
| [Supabase primary broker](supabase/index.md) | Edge gateway, optional FastAPI gateway, workers, clients, installation and operations | Released in `0.0.25` (December 6, 2026); open qualification gates tracked in the progress ledger |
| [Textual TUI](tui/index.md) | Full-screen TUI opened by a bare `oshepherd`; every action runs an `oshepherd` command, which gains `--json` and non-interactive flags | Proposed (decisions recorded December 21, 2026) |
| [Standalone backend](standalone/index.md) | Self-contained server with SQLite state and audit log; workers connect over WebSockets; Tailscale recommended for reach and identity | Proposed (drafted December 21, 2026) |

These documents contain design decisions and acceptance criteria. Start with the
[documentation index](../README.md) for user guides. Supabase is the primary
onboarding path; existing FastAPI + Celery + Redis remains supported, and
`start-api` / `start-worker` retain their Redis defaults.
