# Standalone backend

Drafted and decisions recorded December 21, 2026 against `0.0.26rc1`. Status:
proposed, not started.

This plan adds a third backend that needs no external services: no Redis, no
Celery, no Supabase. One `oshepherd` server receives the Ollama API requests,
keeps its state in SQLite, and sends each job to a worker over a WebSocket
that the worker opens. Workers run next to Ollama, as they do today.

The backend works on any network the workers can reach the server on.
[Tailscale](https://tailscale.com/) is the recommended network: every device
on the tailnet can reach the server by name, the tunnel is encrypted, and
access rules decide who may connect. This follows the same pattern as
[Rex](https://www.superlogical.com/rex), which serves its API on the tailnet
and lets Tailscale handle reach and identity.

## Why a third backend

| | Redis + Celery | Supabase | Standalone |
| --- | --- | --- | --- |
| Services to run | Redis, API, workers | Supabase project, workers | `oshepherd` server, workers |
| Time limits | None | Edge: 150 s idle, 150 s / 400 s per run | None from a platform; our own settings |
| Workers need an incoming port | No | No | No |
| State and audit | Celery results in Redis | Postgres | SQLite on the server |
| Worker identity | None | Supabase Auth | Enrollment tokens |

The Supabase time limits are the main reason for this work
([implementation.md](../supabase/implementation.md)). The Redis backend has no
such limits, but it needs Redis and Celery, and it has no worker identity or
audit trail.

With only one Ollama machine, nobody needs oshepherd for this: setting
`OLLAMA_HOST=0.0.0.0` already shares Ollama on a tailnet. oshepherd's value is
putting several machines behind one address, with a queue, routing by model,
worker identity and an audit log. The setup guide says so.

## Decisions

| Question | Decision |
| --- | --- |
| Name | `standalone`. Commands live under `oshepherd standalone ...`. |
| Transport between server and workers | One WebSocket per worker, opened by the worker to the server. Jobs, records, results, errors and cancellations travel over it as JSON messages. |
| Who opens the connection | The worker. It only makes outgoing connections, so it works behind NAT and without Tailscale. |
| Heartbeats | WebSocket ping/pong (every 20 s, 20 s timeout). There are no application-level pings. |
| State | SQLite on the server from the first phase: workers, clients, jobs and the audit log. |
| Worker state | None, apart from its private token file. |
| Server processes | Exactly one. Live connections and the dispatcher are in memory; SQLite holds the record. |
| How UIs read state | Only through `oshepherd standalone ... --json` commands, as the [project rule](../tui/index.md#the-rule-every-tui-action-is-a-command) requires. The SQLite schema is internal. |
| Tailscale dependency | None. oshepherd works without Tailscale installed. `serve --tailscale` optionally runs the `tailscale` CLI; see [Tailscale](#tailscale). |
| Prompts and outputs | Never stored. The database holds metadata only. |
| Network | Tailscale recommended (`tailscale serve` or the tailnet address). Plain LAN needs TLS, or an explicit insecure flag. |
| Packaging | A `standalone` extra with pinned `httpx` (for `OllamaExecutor`) and `websockets`. SQLite comes with Python. |

## Architecture

```
 clients (any Ollama client)                     workers (next to Ollama)
   │  HTTP: /api/chat, /api/generate, ...          │
   ▼                                               │ WebSocket, opened by the worker
 ┌──────────────────────────────────────┐          │ hello / job / record / result / cancel
 │ oshepherd standalone serve           │◄─────────┘
 │  FastAPI routes (same 9 as today)    │
 │  dispatcher (in memory)              │──► SQLite (WAL): workers, clients, jobs, events
 └──────────────────────────────────────┘
```

A request goes through these steps:

1. A client calls a route. The server validates and normalizes the payload
   with the existing request models (`normalize_request`), writes a `jobs` row
   with status `queued` and an audit event.
2. The dispatcher picks a connected worker that has the model and a free slot,
   and sends it a `job` message. The row becomes `running`.
3. The worker runs the job with
   [`OllamaExecutor`](../../../oshepherd/worker/executor.py), which already has
   no broker concerns and enforces `RECORD_BYTES` / `RESULT_BYTES`. It sends
   `record` messages for streams and one `result` message otherwise.
4. The server forwards records to the client as NDJSON as they arrive, or
   returns the result. The row becomes `succeeded` or `failed`, with timings and
   token counts.

### Why WebSockets

The alternatives were workers pulling jobs over HTTP (long polling, results
uploaded in a second request) and the server pushing jobs to workers (each
worker accepts incoming connections). A WebSocket opened by the worker keeps
the advantages of both:

- **Outgoing only.** As with pulling, the worker needs no open port.
- **Instant hand-out.** As with pushing, the server sends a job the moment a
  slot is free. There is no polling delay and no long-poll bookkeeping.
- **Streams by design.** Records return on the same connection, in order.
  Several jobs share it, told apart by job id.
- **Free heartbeat.** Ping/pong detects a dead worker; nothing else is needed.

The costs, and how the design handles them:

- **One connection carries all of a worker's jobs.** If it drops, every running
  job on that worker fails or is retried (see [Failure rules](#failure-rules)).
- **A slow client cannot slow the socket down**, because that would stall the
  worker's other jobs. Each job gets a bounded buffer on the server. When a
  client falls behind by more than `RESULT_BYTES`, its job fails with
  `slow_reader` and the worker is told to cancel it.
- **Message size.** The WebSocket `max_size` is `RECORD_BYTES` plus envelope
  overhead. A larger message closes the connection.

## Wire protocol

All messages are JSON text frames carrying `"v": 1` and a `type`. The contract
lives in `protocol/standalone/v1/` (README, schema, fixtures), following
[`protocol/supabase/v1`](../../../protocol/supabase/v1/README.md).

| Type | Direction | Fields |
| --- | --- | --- |
| `hello` | worker → server | `name`, `version`, `capacity`, `models` (from the worker's `/api/tags`) |
| `welcome` | server → worker | `worker_id`, limits the server will enforce |
| `models` | worker → server | `models`, sent when the local list changes (checked every 60 s) |
| `job` | server → worker | `id`, `operation`, `payload` (normalized), `stream` |
| `record` | worker → server | `id`, `data` (one stream record) |
| `result` | worker → server | `id`, `data` (whole non-stream result) |
| `error` | worker → server | `id`, `code`, `message` |
| `cancel` | server → worker | `id`, `reason` |
| `drain` | worker → server | none; stop sending new jobs, running ones finish |

Authentication happens on the WebSocket handshake: `Authorization: Bearer
<worker token>`. An unknown or revoked token is refused before the upgrade.
Revoking a connected worker closes its socket with a fixed close code.

## Server

- **Single process.** The backend refuses `WORKERS > 1`. The server mostly
  waits on network I/O, so one async process is enough. The current
  `ApiConfig.WORKERS` default (`cpu_count() - 1`) does not apply to it.
- **Dispatcher.** First in, first out per model. Among the workers that have the
  model and a free slot, the one with the fewest running jobs wins. If no
  connected worker lists the model, the request fails at once with Ollama's
  "model not found" response instead of waiting.
- **Routes.** The nine existing routes keep their HTTP behaviour, checked by the
  `protocol/v1` fixtures:
  - `generate`, `chat`, `embeddings` and `systemone` become jobs.
  - `show` is a job with a short timeout, sent to a worker that has the model.
  - `tags` and `ps` merge what the connected workers report.
  - `version` and health are answered by the server.
- **Restart.** On start, every job that is not finished is marked `failed` with
  `server_restarted`. Workers reconnect on their own.
- **Shutdown.** The server stops accepting requests, lets running jobs finish
  for up to `DRAIN_SECONDS`, then fails the rest.

### Time limits

These are settings, not platform limits:

| Setting | Default | Meaning |
| --- | --- | --- |
| `QUEUE_SECONDS` | 300 | Longest wait for a free worker |
| `FIRST_RECORD_SECONDS` | 600 | Longest silence before the first record; covers model loading |
| `IDLE_SECONDS` | 120 | Longest silence between records |
| `JOB_SECONDS` | none | Optional cap on a whole job |
| `DRAIN_SECONDS` | 20 | Shutdown grace period |

### Failure rules

| What happens | Result |
| --- | --- |
| Worker lost before it sent anything | The job goes back to the front of the queue, once. A second loss fails it with `worker_lost`. |
| Worker lost after the first record | The client stream ends with `{"error": "...", "done": true}`, the shape the Redis gateway uses today. The job fails with `worker_lost`. No retry, because the client already has part of the output. |
| Client disconnects | The server sends `cancel`. The worker closes its Ollama request, which stops generation. The job ends as `cancelled`. |
| Ollama returns an error | The worker sends `error`; the client gets today's error response. |
| A time limit passes | `cancel` to the worker; the job fails with `queue_timeout`, `first_record_timeout`, `idle_timeout` or `job_timeout`. |

## Worker

- `oshepherd standalone worker` connects, sends `hello`, and runs up to
  `CAPACITY` jobs at once with `OllamaExecutor`.
- It reconnects with exponential backoff (1 s up to 30 s, with jitter).
- On SIGTERM it sends `drain`, finishes running jobs for up to `DRAIN_SECONDS`,
  then closes.
- It stores nothing but its token file (mode 0600, written with the existing
  `private_files` helpers).

## SQLite

The database is one file in a private directory (0700, file 0600). It runs in
WAL mode with `synchronous=NORMAL`. Access goes through one module and off the
event loop (`asyncio.to_thread`), with one writer connection. Schema versions
use `PRAGMA user_version`, with forward-only migrations.

| Table | Contents |
| --- | --- |
| `workers` | id, name, token hash, capacity, models, created / last seen / revoked times |
| `clients` | id, name, token hash, created / revoked times (phase 3) |
| `jobs` | id, client, worker, operation, model, stream, status, error code, queued / started / first record / finished times, request and response bytes, prompt and eval token counts, attempts |
| `events` | Audit log: time, kind, actor (worker, client or Tailscale login), job, detail JSON |

- Tokens are stored as SHA-256 hashes, never in plain text.
- Prompts and outputs are never written. A test checks that a known prompt
  string never appears in the database file.
- Finished jobs and events older than `RETAIN_DAYS` (default 30) are deleted
  every hour.

The schema is internal and may change in any migration. UIs and scripts read
the same data through commands, whose output follows `protocol/cli/v1`:

```
oshepherd standalone workers list --json
oshepherd standalone jobs list --json [--status running] [--since 1h]
oshepherd standalone audit --json [--follow]
```

## Tailscale

oshepherd does not depend on Tailscale. Workers and clients connect to a URL,
and on a tailnet that URL is the server's tailnet name:

| Setup | Server listens on | Workers and clients use |
| --- | --- | --- |
| Tailnet address | The machine's tailnet IP (`100.x.y.z`), port 5001 | `http://host.<tailnet>.ts.net:5001` (workers: `ws://...`) |
| `tailscale serve` | `127.0.0.1:5001` | `https://host.<tailnet>.ts.net` (workers: `wss://...`), with identity headers |

The second setup needs one `tailscale` CLI command. Unlike Supabase, there is
nothing to provision, so oshepherd does not wrap a Tailscale workflow. It
offers one convenience:

- `oshepherd standalone serve --tailscale` checks `tailscale status --json`
  (running, MagicDNS on, HTTPS certificates enabled) and fails with a fixed
  error code and the missing step otherwise.
- It then runs `tailscale serve http://127.0.0.1:<port>` in the **foreground**
  as a child process, for as long as the server runs. Foreground mode leaves no
  saved serve configuration, so stopping oshepherd also stops publishing it.
  oshepherd never runs `tailscale serve --bg`, `tailscale up` or any command
  that changes the tailnet or the node's saved settings.
- It reads the HTTPS URL from the status output and prints it, with the
  `ws`/`wss` URL workers should use.
- If the machine already has a serve configuration for that port, oshepherd
  leaves it alone and fails with `tailscale_serve_in_use`.
- On Linux, `tailscale serve` needs root, or `tailscale set --operator=$USER`
  once. oshepherd reports that step; it never runs `sudo`.

Without `--tailscale`, the setup guide shows the same `tailscale serve`
command for people who prefer to run it themselves.

## Security

- **Worker enrollment.** `oshepherd standalone invite --name NAME` creates a
  one-time invitation (server URL plus a one-time secret, valid 24 h).
  `oshepherd standalone join --invitation-stdin` trades it for a long-lived
  worker token. Invitations follow the Supabase rules: never printed by default,
  passed on stdin or in a private file.
- **Revocation.** `oshepherd standalone workers revoke NAME` takes effect at
  once, including on a connected worker.
- **Clients.** In phase 1, any caller that can reach the server may use it, as
  with the Redis backend today, so the network is the gate. In phase 3,
  optional named client tokens (`Authorization: Bearer`) mirror `oshepherd
  client`.
- **Tailscale identity.** Behind `tailscale serve`, the server records the
  `Tailscale-User-Login` header in the audit log, and may restrict access to
  listed logins. The header is trusted only when the server listens on
  loopback. Otherwise any caller could fake it.
- **Plain connections.** The server refuses to listen on an address that is
  neither loopback nor in the tailnet ranges (`100.64.0.0/10`,
  `fd7a:115c:a1e0::/48`) unless TLS is configured or
  `--insecure-plain-http` is passed. On a plain LAN, worker tokens would
  otherwise cross the network unencrypted. Some carrier networks also use
  `100.64.0.0/10`, so the check only prevents mistakes; it does not prove the
  address belongs to Tailscale.

## Commands

All of them take `--json`, following `protocol/cli/v1`.

| Command | Action |
| --- | --- |
| `oshepherd standalone serve [--tailscale]` | Run the server, optionally published with `tailscale serve` |
| `oshepherd standalone invite --name NAME` | Create a worker invitation |
| `oshepherd standalone join` | Enroll this machine and run its worker in the foreground |
| `oshepherd standalone worker` | Run an enrolled worker |
| `oshepherd standalone workers list\|revoke` | Inspect and revoke workers |
| `oshepherd standalone clients create\|list\|revoke` | Named client tokens (phase 3) |
| `oshepherd standalone jobs list` | Job history and running jobs |
| `oshepherd standalone audit [--follow]` | Audit events |

The group loads lazily, like the Supabase commands, so Redis users do not need
the `standalone` extra.

## Testing

- **Automated tests never need Tailscale.** Code that runs the `tailscale` CLI
  takes an injected runner, as `supabase_cli.py` does, and tests replay
  recorded `tailscale status --json` outputs. Server and worker tests run over
  loopback, with a fake Ollama transport like the existing executor tests.
- **One developer machine with Tailscale running** covers phases 0–3: server,
  two worker processes sharing one Ollama (enough for S4 and S8) and clients,
  all through the machine's tailnet name. It needs MagicDNS and HTTPS
  certificates enabled on the tailnet.
- **Manual checks touch the real tailnet.** Phase 0 and S12 publish a port with
  `tailscale serve`, so the developer runs them by hand and records the results
  with the date. Tests never run them.
- **S12 needs a second machine** running a worker, plus a phone or another
  device as the client.

## Phases

| Phase | Scope | Done when |
| --- | --- | --- |
| 0. Checks | Confirm: foreground `tailscale serve` leaves no saved configuration after it exits; `tailscale serve` forwards WebSocket upgrades; closing the `httpx` stream stops Ollama generation; `Tailscale-User-Login` arrives as documented; SQLite writes in a thread keep request latency flat under 50 concurrent streams | Results written in `experiments.md` |
| 1. Core | SQLite schema and migrations, invite/join/worker tokens, WebSocket endpoint, dispatcher, non-stream `generate` / `chat` / `embeddings`, audit events, `serve` / `invite` / `join` / `worker` / `workers` commands, `protocol/standalone/v1` | S1, S4, S6, S7, S8 |
| 2. Streaming | Streams, cancellation, failure rules, time limits, drain | S2, S3, S5 |
| 3. Full surface | `show` / `tags` / `ps` / `version` / `systemone`, client tokens, Tailscale identity and `serve --tailscale`, `jobs` / `audit` commands, retention | S1 (all routes), S9, S10, S11 |
| 4. Guides | Setup guide (Tailscale and LAN with TLS), walkthrough, TUI screens | S12 |

## Acceptance criteria

| Id | Criterion |
| --- | --- |
| S1 | The `protocol/v1` route fixtures pass against the standalone backend, for every route in scope at that phase. |
| S2 | Streamed output matches the `*.legacy.ndjson` fixtures byte for byte. |
| S3 | A 30-minute stream completes without error. |
| S4 | Killing a worker before its first record completes the job on another worker. Killing it after the first record ends the client stream with an error record and marks the job `worker_lost`. |
| S5 | Closing the client connection stops generation on the worker's Ollama within 2 s. |
| S6 | Unknown and revoked tokens are refused at the handshake. Revoking a connected worker closes its socket and fails its running jobs. |
| S7 | After a server restart, unfinished jobs are `failed` with `server_restarted`, and workers reconnect without help. |
| S8 | A worker with capacity N never runs more than N jobs. |
| S9 | Every job has a row with timings and token counts. A known prompt string never appears in the database file. |
| S10 | Listening on a non-loopback, non-tailnet address without TLS fails unless `--insecure-plain-http` is passed. |
| S11 | Every action in the Commands table works with `--json` and validates against `protocol/cli/v1`. |
| S12 | Two machines and a phone on a real tailnet: the phone's Ollama client streams from a worker on another machine through `tailscale serve`. Recorded with the date. |

## Open questions

- Should `join` and `invite` become top-level commands that pick the backend
  from the invitation, instead of living under `standalone`?
- Should storing prompts and outputs be an opt-in setting for debugging, or
  stay impossible?
- Is phase 1 without client tokens acceptable on a shared tailnet, or should
  client tokens move to phase 1?

### Unverified assumptions (phase 0)

The design relies on these, and none has been tried yet. Each has a fallback
if it turns out false.

| Assumption | Relied on by | If false |
| --- | --- | --- |
| Foreground `tailscale serve` leaves no saved serve configuration after it exits | `serve --tailscale` | Drop `--tailscale`; the setup guide documents the manual command and how to turn it off. oshepherd never edits saved serve settings. |
| `tailscale serve` forwards WebSocket upgrades | Workers connecting through `wss://` | Workers connect to the tailnet address (`ws://host.<tailnet>.ts.net:5001`); clients still use `tailscale serve`. |
| `tailscale serve` adds `Tailscale-User-Login` for tailnet users | Tailscale identity in the audit log and login allow lists | Look callers up with `tailscale whois --json <ip:port>`, or leave identity to client tokens. |
| Closing the worker's `httpx` stream stops generation in Ollama | Cancellation (S5) | Cancellation only frees the worker slot; Ollama finishes the reply in the background. S5 changes to match. |
| SQLite writes in a thread keep request latency flat under 50 concurrent streams | The SQLite design | One writer task that batches writes in short transactions. |

[All plans](../index.md)
