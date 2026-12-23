# Textual TUI

Drafted December 14, 2026; decisions recorded December 21, 2026 against
`0.0.26rc1`. Status: proposed, not started.

This plan adds a full-screen terminal UI built with
[Textual](https://textual.textualize.io/). The UI is a front end for the
`oshepherd` commands: it runs them as child processes and never performs an
action itself. The plan records the rule that follows from this, the command
changes the rule requires, the output contract that protects those commands'
machine output, the phases and the acceptance criteria (T1–T10).

## Decisions

| Question | Decision |
| --- | --- |
| How is it started? | A bare `oshepherd` opens the TUI when the `tui` extra is installed and stdin/stdout are a terminal. Otherwise it prints the help, as it does today. `oshepherd tui` opens it explicitly and gives a clear error if the extra is missing. |
| Packaging | A separate `tui` extra: `tui = ["textual==<exact version>"]`. |
| Layout | Full screen. The log section is always visible. |
| Architecture | Every action is an `oshepherd` command run as a child process (the rule below). |

## The rule: every TUI action is a command

> Anything a user can do in the TUI can also be done with an `oshepherd`
> command. The TUI only runs commands and shows their output.

This keeps the CLI the single source of behaviour. It also lets a later native
desktop app reuse the same contract: run the same commands, read the same
output. To keep the rule from eroding:

- The TUI never imports `oshepherd.backends`, `oshepherd.api` or
  `oshepherd.worker`. Every action, read-only views included, goes through one
  module (`oshepherd/tui/commands.py`) that builds the argument list and starts
  `sys.executable -m oshepherd.cli ...`. This uses the same interpreter and the
  same installed version.
- A contract test parses every argument list that `commands.py` can produce
  with Click (`main.make_context`), so a renamed or removed option breaks
  the build, not the user.
- The log section shows each command line as it starts. Secrets never appear
  in arguments (see below), so the line is always safe to show, and users can
  copy it into a shell or script.

The rule also applies to [AGENTS.md](../../../AGENTS.md), so that new work
follows it too.

## Commands the rule requires

Today's interactive commands cannot be driven by another program: `share`
prompts for organization, region, project and confirmations, and prints plain
text. The rule therefore needs a machine interface on the commands, and this
work is useful on its own (scripts, CI, a future app).

### Machine output: `--json`

Commands used by the TUI gain `--json`. With it:

- stdout carries only JSON Lines events: `{"event": "progress", "step":
  "cloud_ready", "message": "..."}`, `{"event": "result", ...}` and `{"event":
  "error", "code": "...", "message": "..."}`. The progress steps are the ones
  `share` already reports through `on_event` (`cloud_ready`,
  `worker_connected`, `maintenance_ready`, `inference_verified`,
  `sharing_foreground`). `join` gains the same events.
- Human-readable messages and logs go to stderr. The TUI streams stderr into
  the log section.
- The command never prompts. A missing answer fails with an `error` event
  that names the flag to pass.
- The command exits when its stdin closes. If the TUI dies, a foreground
  `share` or `join` stops and cleans up instead of running on unseen. When a
  secret is passed on stdin (see Secrets), it is the first line, and stdin
  stays open after it; only a later end of input means stop.

Commands that already print JSON (`client list`, `service status`, the
`supabase ...` operator commands) keep that output when run without `--json`.
With `--json` they print the same value inside one `result` event. Their
current output is often spread over several lines (`indent=2`), so it could not
be JSON Lines as it is.

### Output contract: `protocol/cli/v1`

Once `--json` exists, programs depend on it: the TUI, user scripts, and later a
native app that may ship separately from the `oshepherd` it runs. Renaming an
event or removing a field would then break those programs silently. The CLI
output therefore gets the same treatment as the HTTP API in
[protocol/](../../../protocol/README.md): a versioned, documented and tested
contract.

| Artifact | Contract |
| --- | --- |
| `protocol/cli/v1/README.md` | The documentation: event types, fields, exit codes, error codes, and the compatibility rules below |
| `protocol/cli/v1/events.schema.json` | Draft 2020-12 schema exported from the event models |
| `protocol/cli/v1/fixtures/<command>.<scenario>.jsonl` | Reviewed transcripts of `--json` output, one per scenario (share success, share stopped, join missing invitation, client list, ...) |
| `protocol/cli/v1/released.schema.json` | The schema as last released, frozen at release time |

The code side:

- Every event is a Pydantic model in one module (`oshepherd/cli_protocol.py`)
  carrying `"v": 1`. Commands emit events only through it; they never print
  hand-built JSON.
- Exit codes: 0 success, including a requested stop of a foreground `share`
  or `join` (as today: "Worker and cleanup stopped." and exit 0), with a
  final `result` event saying it stopped; 1 error (with an `error` event) or
  aborted setup; 2 usage error (Click's default).
- `code` in an `error` event is stable and listed in the README; programs
  match on it. `message` is for display and may be reworded at any time.
  The codebase already uses snake_case codes such as `installation_disabled`.
- `oshepherd protocol --json` reports the protocol versions this install
  supports, so a separately shipped app can check before running anything.

Compatibility rules, written in the README:

- **Producers** (the commands) may add event types and optional fields.
  Within v1 they never remove, rename, retype or make a field required. A
  rename keeps both fields for one release, then a new version number drops
  the old one.
- **Consumers** (TUI, scripts, apps) check `v`, ignore unknown fields and
  event types, and match errors on `code`, not `message`.
- Any change under `protocol/cli/` gets a line in the release notes.

As in `protocol/v1`, tests read the checked-in files; they never build
expected values with the code under test.

### Answers as flags

Every prompt gets an equivalent option. Without the option, the command
prompts as it does today, so interactive use does not change.

| Prompt today | Option |
| --- | --- |
| Authorization menu (1/2/3, with disabled options and reasons) | `--authorization token\|cli-token\|cli` |
| Organization number / new organization name | `--organization ID` or `--create-organization NAME` |
| Region number | `--region CODE` |
| Project number / new project name | `--project REF` or `--create-project NAME` |
| Each "Authorize ..." confirmation | `--yes` |
| Join invitation code | existing `--invitation-file`, or new `--invitation-stdin` |
| Personal access token | `--token-stdin` |

`--yes` only confirms targets that the other flags name explicitly. It never
picks a default organization or project, which keeps the current rule that
writes need a deliberate selection.

### Secrets

Secrets never go into arguments or environment variables, which other
processes can read. They go through stdin (`--token-stdin`,
`--invitation-stdin`) or through the private files the commands already use.
The TUI writes the value as the first line of the child's stdin, keeps stdin
open, and discards the value. End of input before that line is an error, not a
stop.

### New commands

Before it can offer choices, the guided setup needs to discover them. Each of
these is a new command with `--json`:

- `oshepherd status`: state directory, installation stage, worker session,
  service status. This feeds the Home screen.
- `oshepherd supabase auth-options`: the three authorization modes and, for a
  disabled one, the reason (`supabase_cli.login_unavailable_reason`).
- `oshepherd supabase authorize`: saves the chosen authorization privately,
  as the wizard already does with `supabase-setup-token.json`. The commands
  below then reuse it without asking for the token again.
- `oshepherd supabase orgs`, `oshepherd supabase regions --organization ID`
  and `oshepherd supabase projects`.

These wrap the functions the wizard already calls (`organizations`,
`available_regions`, `discover_projects`). Shared Ollama models come from the
local discovery that `share` already uses (`discover_ollama`), exposed as
`oshepherd models --json`.

## TUI runtime

- Each command runs with `asyncio.create_subprocess_exec` in an async worker
  on Textual's own event loop. There are no threads and no signal-handler
  workarounds: the child keeps its existing Ctrl-C handling.
- Stop sends SIGINT to the child, which is exactly what Ctrl-C does today, so
  the worker and Storage cleanup stop through their existing `finally` blocks.
  If the child does not exit within a bounded time, the TUI sends SIGTERM and
  says so in the log.
- In Textual 8, Ctrl+C no longer quits and Ctrl+Q does. While a foreground
  command is running, Ctrl+Q asks "Stop sharing and quit?", stops the child as
  above and exits only once it has finished.
- Each command starts a new Python process (a fraction of a second). That is
  acceptable for actions; the Home screen refreshes `status` on demand, not by
  polling.

## Layout and screens

Full screen, keyboard first, usable at 80×24:

```
┌ oshepherd 0.0.26 ─────────────────────── state: ~/.local/state/oshepherd ┐
│ Home │ Share │ Join │ Invite │ Clients │ Service                          │
├──────────────────────────────────────────────────────────────────────────┤
│  main area: forms, selection lists, progress steps, endpoint              │
├─ Log ────────────────────────────────────────────────────────────────────┤
│ $ oshepherd share --json --organization … --project … --yes               │
│ 12:04:10 INFO Worker connected; local models registered.                  │
└──────────────────────────────────────────────────────────────────────────┘
```

The log section is a `RichLog` docked below the main area. It is always
visible. A key enlarges it to most of the screen and back, and it can never
be hidden. It keeps the output of every command run in this session.

| Screen | Content | Commands |
| --- | --- | --- |
| Home | Installation stage, worker session, service status, next actions | `status` |
| Share | Steps: authorization (disabled options greyed with their reason), organization, region, project, model, worker name, capacity, `--check` toggle; review; run | `supabase auth-options`, `supabase authorize`, `supabase orgs/regions/projects`, `models`, `share` |
| Run view (Share and Join) | Progress steps, endpoint and client-config path, Stop | the running `share` / `join` |
| Join | Invitation code (masked) or file, Ollama URL; run | `join` |
| Invite | Name, capacity, output path | `invite` |
| Clients | Table of named clients; create; revoke (confirm) | `client list/create/revoke` |
| Service | Status; install, start, stop, uninstall | `service ...` |

Every screen is also reachable from the command palette (Ctrl+P). Error text
comes from the command's `error` event, so the CLI and the TUI always show the
same text.

## Packaging and entry point

- `main` becomes `@click.group(invoke_without_command=True)`. With no
  subcommand, an interactive terminal and Textual importable, it opens the TUI.
  In every other case it prints the help as it does now, with the same exit
  code (2, Click's no-arguments help). `--help` and `--version` do not change.
- `oshepherd tui` is registered lazily, as `_OnboardingCommand` already does
  in [cli.py](../../../oshepherd/cli.py). For that, the
  `oshepherd.backends.supabase.` prefix moves into the registration tuple.
  `import oshepherd.cli` never imports Textual.
- Pin Textual exactly in the `tui` extra. Textual 8.2.8 was current on
  December 14, 2026 and supports Python ≥3.9, so it is compatible with our
  ≥3.12. Rich is already locked through FastAPI.
- Code lives in `oshepherd/tui/` (`app.py`, `commands.py`, `screens/`,
  `app.tcss`).

## Phases

0. **Spike (throwaway).** A Textual app that runs a fake long-running command
   as a child process. It checks: stderr streamed into the docked log,
   JSON-line events driving a progress list, Stop sending SIGINT and waiting,
   quit while running, and the child exiting when the app is killed (stdin
   closed).
1. **Machine interface, no TUI yet.** First the output contract:
   `protocol/cli/v1` (README, schema, fixtures, linked from
   [protocol/README.md](../../../protocol/README.md)), the event models and
   the contract tests, with logs moved to stderr under `--json`. Then `--json`,
   answer flags, `--yes`, stdin secrets and stdin-close exit on `share` and
   `join`, and the new commands: `status`, `models`, `protocol`,
   `supabase auth-options`, `supabase authorize`, `supabase orgs`,
   `supabase regions`, `supabase projects`. Interactive behaviour unchanged.
2. **TUI MVP.** The `tui` extra, the bare-`oshepherd` launcher, `oshepherd
   tui`, the layout with the log section, Home, Share, Join, the run view.
3. **Remaining screens.** Invite, Clients, Service, command palette.
4. **Docs and release.** TUI and `--json` sections in
   [setup-supabase.md](../../setup-supabase.md) and the README, a status
   update in the [plans index](../index.md), and a version bump.

## Testing

- The existing `CliRunner` contract tests stay unchanged. They prove that
  interactive behaviour did not change.
- Output contract tests (`tests/contracts/test_cli_protocol.py`):
  - the checked-in `events.schema.json` equals the schema exported from the
    event models, as `test_checked_in_schema_matches_current_model` already
    does for the API;
  - every fixture line validates against the schema;
  - each scenario run with the existing fakes (fake Ollama, the `Cloud`
    Management fake) produces exactly its fixture, apart from fields the README
    marks as variable (timestamps, generated IDs);
  - **stdout purity**: for every command with `--json`, every stdout line is
    a schema-valid event and nothing else is printed;
  - exit codes match the README for success, error, usage error and stop;
  - **compatibility**: compared with `released.schema.json`, nothing is
    removed, renamed, retyped or newly required.
- Phase 1 also tests per command: a missing answer gives an error naming its
  flag, no secret appears in stdout or stderr, `--yes` without an explicit
  target fails, and stdin close stops a foreground command with cleanup.
- The rule test: every argument list from `tui/commands.py` parses with
  `main.make_context`, and no module in `oshepherd/tui/` imports a backend.
- TUI tests use `App.run_test()` and `Pilot`, with `commands.py` pointed at a
  fake command that replays the `protocol/cli/v1` fixtures. The commands and
  the TUI are therefore tested against the same files, and a format change has
  to update both on purpose. They cover the
  share steps, the masked secret input, Stop, quit confirmation and error
  display.
- Leave out snapshot tests (`pytest-textual-snapshot`) at first; they break on
  every styling change.
- CI runs one job without the `tui` extra to check T1 and T2.

## Acceptance criteria

- **T1** Without `--json`, every existing command, option, prompt and message
  is unchanged from `0.0.26`, and `--help`/`--version` print as now. The full contract suite
  passes without Textual installed.
- **T2** A bare `oshepherd` opens the TUI when the extra is installed in an
  interactive terminal, and prints the help otherwise (no extra, piped, CI).
  `oshepherd tui` without the extra exits non-zero with the install command.
  `import oshepherd.cli` does not import Textual.
- **T3 (the rule)** Every TUI action is a command that the log section shows
  and that a user can run in a shell to the same effect. The rule test passes.
- **T4** From an empty state directory, `share` completes in the TUI:
  authorization, organization, region, project, model, cloud ready, worker
  connected and inference verified. No stray terminal output, no secret in
  any command line or log.
- **T5** Stop or quit during sharing stops the worker and cleanup and shows
  "Worker and cleanup stopped." The next `share` resumes from saved state.
  Killing the TUI process makes the child stop as well.
- **T6** `join` with a code, and resuming a saved worker, both reach "Worker
  connected". Stop behaves as in T5.
- **T7** Clients, Invite and Service give the same results as the CLI.
- **T8** Usable at 80×24 using only the keyboard, in macOS Terminal and a
  Linux terminal. The log section stays visible on every screen.
- **T9** For the same failure, the error text matches what the CLI prints.
- **T10** `protocol/cli/v1` documents every `--json` event, exit code and
  error code, and the output contract tests pass: schema equal to the models,
  fixtures valid and reproduced, stdout pure, no incompatible change compared
  with the released schema.

## Non-goals

- Legacy Redis commands (`start-api`, `start-worker`) and the operator
  plumbing (`supabase-maintain`, `supabase-worker-login`, `installer-*`,
  `deploy-edge`, `plan-edge-removal`) get no screens. They stay CLI-only.
- Windows. Private-file handling already assumes POSIX.
- Building the native app itself. This plan only keeps that path open.

## Risks

- **Phase 1 is the larger part of the work.** It touches the guided wizard in
  [provider_cli.py](../../../oshepherd/backends/supabase/provider_cli.py),
  `share` and `join`. The existing tests check only the main prompts and
  messages, so add tests for the full interactive text before changing it.
- **The `--json` output becomes a public contract** that a future app will
  depend on. The output contract above (versioned events, documented rules,
  and a compatibility test against the released schema) turns an accidental
  break into a failing build.
- **Logs currently go to stdout.** `configure_logging` and `worker_logging`
  both use `StreamHandler(sys.stdout)`. `worker_logging` prints short lines
  when that stream is a terminal and JSON events otherwise. Under `--json` they would mix with the
  events and corrupt them. Phase 1 sends them to stderr in that mode, and the
  stdout purity test guards it.
- **Textual releases often.** Pin it exactly and upgrade on purpose, with the
  TUI tests.
- **The child process outliving the TUI** would leave a worker running unseen.
  The stdin-close exit and T5 cover this.
