## Rules

- **Every user interface action is a command.** Anything a user can do in the
  TUI (or any future app) must also be possible with an `oshepherd` command,
  and the UI only runs those commands as child processes. UI code never
  imports `oshepherd.backends`, `oshepherd.api` or `oshepherd.worker`. See
  [docs/plans/tui/index.md](../docs/plans/tui/index.md).
- **`--json` output is a versioned contract** (from phase 1 of the TUI plan).
  Commands emit it only through the event models. Changes follow the
  compatibility rules in `protocol/cli/v1/README.md` and update its schema,
  fixtures and tests in the same change.

<!-- CODEGRAPH_START -->
## CodeGraph

In repositories indexed by CodeGraph (a `.codegraph/` directory exists at the repo root), reach for it BEFORE grep/find or reading files when you need to understand or locate code:

- **MCP tool** (when available): `codegraph_explore` answers most code questions in one call — the relevant symbols' verbatim source plus the call paths between them, including dynamic-dispatch hops grep can't follow. Name a file or symbol in the query to read its current line-numbered source. If it's listed but deferred, load it by name via tool search.
- **Shell** (always works): `codegraph explore "<symbol names or question>"` prints the same output.

If there is no `.codegraph/` directory, skip CodeGraph entirely — indexing is the user's decision.
<!-- CODEGRAPH_END -->
