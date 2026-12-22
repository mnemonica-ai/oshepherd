# Streaming latency: batched writes, then Realtime hints

Drafted December 21, 2026. Status: phases 0 and 1 implemented and measured
locally (see the [progress ledger](progress.md)); phase 2 not started.

A streamed `generate` or `chat` through Supabase is much slower than the same
request sent to the worker's own Ollama. This plan fixes it in two phases:

1. **Batched worker writes** remove the throughput limit. Worker only; no SQL,
   gateway or wire change.
2. **Realtime hints** wake the gateways as soon as output is committed,
   instead of after a 250 ms poll. This makes delivery smooth.

Clients receive the same NDJSON bytes in both phases. Only the chunk
boundaries change, and NDJSON consumers already split on newlines. After
phase 1 a network chunk often holds several records or part of one, so a
client that parses each chunk as one JSON record breaks. The Ollama SDKs and
this repository's examples split on newlines; the
[client walkthrough](../../supabase-client-walkthrough.md) says so.

## Why streaming is slow today

| Cause | Where | Effect |
| --- | --- | --- |
| One awaited `append_output` per Ollama record (about one per token). Ollama is read only after each append returns | [worker.py:286-319](../../../oshepherd/backends/supabase/worker.py#L286-L319) | Tokens per second ≤ 1 / worker round trip. At 100 ms that is about 10 tok/s, whatever the model's speed |
| Each append locks the cluster and worker rows, looks up a replay receipt, inserts the chunk and writes a `worker_operations` receipt | `lock_worker`, `worker_replay`, `worker_finish`, `oshepherd.append` in the migrations | Every token pays a full transaction. Contradicts "No per-token database updates" in [implementation.md](implementation.md#L304) |
| A gateway that has caught up sleeps 250 ms before the next `read_updates` | Edge [gateway.ts:391](../../../supabase/functions/ollama/gateway.ts#L391), FastAPI [gateway.py:168](../../../oshepherd/backends/supabase/gateway.py#L168) | Up to 250 ms added to every burst |

Expected effect of each phase:

| | Today | After phase 1 | After phase 2 |
| --- | --- | --- | --- |
| Throughput | ≤ 1 record per worker round trip | About the model's rate | About the model's rate |
| Delay from committed output to client | Read RTT + up to 250 ms | Same | Hint delivery (about 50 ms) + read RTT |
| Database writes per stream | One per token | One per worker round trip | Same, plus one hint per write |

## Decisions

| Question | Decision |
| --- | --- |
| Client and wire contract | Unchanged. Same bytes; chunk boundaries may differ |
| Batching policy | Self-clocked. One append is in flight at a time; the next carries everything buffered meanwhile, up to `CHUNK_BYTES` (64 KiB). No timers, no tuning settings |
| Source of output | Durable chunks stay the only source. Realtime carries hints with no prompt or token content, as [implementation.md](implementation.md#L93) requires |
| Who sends hints | The database, from inside the committing transaction (`realtime.send`). Workers need no Realtime client |
| When a hint is missed | Gateways keep the 250 ms poll as a fallback. A missed hint costs latency, never output |
| Rollout | Phase 1 ships alone. Phase 2 is an additive migration plus gateway changes, behind `OSHEPHERD_REALTIME_HINTS` until V13 passes |

## Phase 0: baseline

Measure before changing anything, and record results in the
[progress ledger](progress.md).

- Targets: Ollama directly on the worker host, the Edge gateway and the
  FastAPI gateway. Same model and prompt, `temperature: 0`, `num_predict: 512`.
- Metrics, all from the client side:
  - **TTFT**: request start to the first record with a non-empty `response`
    or `message.content`.
  - **Delivered rate**: `eval_count` from the final record ÷ time from the
    first to the last byte.
  - **Model rate**: `eval_count / eval_duration` from the same final record.
    This is what Ollama itself measured.
  - **Gap p50/p95**: time between chunk arrivals.
- Also record the worker's round trip to Supabase: the median of 20
  `heartbeat_and_claim` calls, timed by the benchmark test around the
  worker's RPC client.
- Requests send `"format": ""`. The legacy generate default is `"json"`, which
  makes a model stop after a few tokens of a story prompt.

A small script, `scripts/stream_benchmark.py`, prints these metrics for one
URL and key. Later phases reuse it. The opt-in
`tests/integration/supabase/test_stream_benchmark.py` runs it against Ollama
and both gateways on the local stack, asserts B1, and prints the worker's
`heartbeat_and_claim` round trip. The same module checks B3 with a fake
upstream and needs no model.

## Phase 1: batched worker writes

Change only the streaming branch of `SupabaseWorker._execute`
([worker.py:284-322](../../../oshepherd/backends/supabase/worker.py#L284-L322)).

- **Reader task.** Iterates `executor.iter_records` and keeps today's
  per-record checks (`RECORD_BYTES`, `max_output_bytes`). It passes the bytes
  of each non-final record to the writer. On the `done` record it passes the
  final fragments and stops.
- **Writer.** Waits for at least one record, then takes everything buffered.
  It splits that buffer with `utf8_fragments`: records are whole UTF-8, so
  their concatenation is valid. Each fragment is one `append_output` with the
  next `seq`. After the final marker, it flushes the buffer and calls
  `finish_job` with the final fragments, as today.
- **Bounded buffer.** The reader waits while 256 KiB or more is buffered, so
  a slow append stops reading Ollama instead of growing memory (V08).
- **Errors.** The reader runs as a task beside the writer, inside the
  existing `asyncio.timeout`. A `TaskGroup` would wrap errors in an
  `ExceptionGroup` and break the existing `except` mapping. A writer failure
  cancels the reader. A reader failure lets the writer flush what was read,
  then re-raises, so records read before the error stay durable as today.
  `OutputTooLargeError`, `IncompleteOutputError` and the `RpcError` mapping
  keep their current codes and outcomes. A heartbeat stop still cancels the
  whole attempt.
- **Ordering and retries.** With one append in flight, `seq` stays
  contiguous, which the SQL requires. Each append keeps its own
  `operation_id`, so transport retries replay exactly as today (V03).
- **Compatibility.** No migration, gateway, wire or config change. Existing
  gateways read the larger chunks unchanged, and old and new workers can run
  side by side.
- **Release.** Refresh the release manifest hashes with
  `uv run --locked python -m scripts.build_supabase_release`
  ([development handoff](development-handoff.md#L70)).

### Phase 1 tests

- Fake RPC whose append sleeps, with a fake executor yielding N records at
  once:
  - fewer than N appends;
  - chunk contents plus final fragments equal the concatenated records,
    byte for byte;
  - `seq` runs contiguously from 1, and `finish_job` comes last.
- Fake RPC with no delay: same bytes, even if every record gets its own
  append.
- A multi-byte character across the 64 KiB boundary, and one record larger
  than `CHUNK_BYTES`.
- A reader error (record too large, missing `done`): same outcome as today,
  and no `finish_job`.
- An append error mid-stream: the reader is cancelled, and the
  ambiguous-outcome handling is unchanged.
- The execution deadline, a heartbeat stop and an Ollama disconnect
  mid-stream: same outcomes as today, and the Ollama read is closed.
- Existing `tests/integration/supabase/test_worker.py`, `test_edge.py` and
  `test_fastapi.py` pass unchanged. They cover exact NDJSON bytes (V01).
- `test_stream_benchmark.py` on the local stack: B1 with a real model, B3,
  and byte-exact output through Edge and FastAPI when chunks hold many
  records and split them mid-line.

## Phase 2: Realtime hints to gateways

### 2.1 Spike (before code)

Answer these questions, and record the answers under
[experiments](experiments/README.md):

1. Is `realtime.send(payload, event, topic, private)` available on the
   hosted and local projects we support? Is a hint delivered only after its
   transaction commits? What is the median and p95 delay from commit to an
   Edge subscriber?
2. Can the gateway credential (`OSHEPHERD_GATEWAY_KEY` or the service-role
   key) join a private channel when no RLS policy grants access? Are workers
   (authenticated JWT) and anon callers refused (V10)?
3. What does subscribing cost per Edge request? Measure the join time, and
   check the limits on concurrent connections (200 Free, 500 Pro) and
   peak-connection billing.
4. How many messages per second do 1, 5, 10 and 25 streams send? Each hint
   counts as 1 sent plus 1 per subscriber. Compare against the 100 (Free)
   and 500 (Pro) messages-per-second limits.

If question 1 or 2 fails, stop after phase 1 and decide again.

### 2.2 SQL (additive migration)

- New function `oshepherd.hint(job uuid, seq integer)`. It calls
  `realtime.send(jsonb_build_object('seq', seq), 'progress',
  'oshepherd:job:' || job, true)` only when
  `to_regprocedure('realtime.send(jsonb,text,text,boolean)')` exists.
  Projects without Realtime behave exactly as after phase 1.
- Call it from:
  - `append_output`, after `oshepherd.append`;
  - `oshepherd.terminal`, which every terminal transition already goes
    through (success, failure, expiry, cancellation, cluster disable).
- No RPC signature or response changes. Hints carry no content, so they add
  no retention concern.
- No throttling in the first version. Add a per-job minimum interval only if
  V13 hits the rate limits.
- Mirror the migration into `oshepherd/backends/supabase/release/` and
  rebuild the manifest.

### 2.3 Edge gateway

- Only for streamed jobs: after `submit_job`, subscribe to the private
  channel `oshepherd:job:<id>` with the gateway key.
- In `pull()`, replace `await pause(poll, …)` with whichever comes first: a
  hint, the poll interval, or an abort. Unsubscribe in `close()` and
  `cancel()`.
- If subscribing fails or the channel closes (for example, rate-limited),
  fall back to plain polling. The client gets no error.
- Add a pinned `supabase-js` (or `realtime-js`) import, mirrored into
  `release/functions/ollama/`.
- Behind `OSHEPHERD_REALTIME_HINTS`. It defaults to off until V13 passes,
  then on.

### 2.4 FastAPI gateway

Same behaviour in `GatewayRequest.chunks`, using one shared Realtime
connection per process ([implementation.md](implementation.md#L93)). This adds
the `realtime` package to the `supabase` extra. It can ship after the Edge
change.

### 2.5 Docs

The local walkthrough starts Supabase with `--exclude realtime`
([supabase-walkthrough.md](../../supabase-walkthrough.md#L89)). Keep Realtime
running when hints are enabled, and say so in the cloud and local
walkthroughs.

### Phase 2 tests

- Deno `gateway_test.ts`, with a fake hint source:
  - a hint wakes the read before the poll would;
  - dropped, duplicated or out-of-order hints still give complete output
    (V05);
  - a failed subscription falls back to polling.
- SQL integration:
  - one hint per append and one on each terminal transition;
  - no hint when the transaction rolls back;
  - hint payloads contain only `seq`.
- Auth: a worker JWT, an anon key and an API-key caller cannot join a job
  channel (V10).

## Where each check runs

Both phases are developed and tested against the isolated local stack used by
`tests/integration/supabase` (`127.0.0.1:55321`). Hosted runs are only for the
numbers that depend on Supabase's network and plan limits.

| Check | Local stack | Hosted project |
| --- | --- | --- |
| Phase 1 and 2 correctness: exact bytes, sequence, errors, V05, V08, V10 | Yes | Smoke test only |
| Spike questions 1–2: `realtime.send` exists, only the gateway can join job channels | Yes, first | Confirm |
| B1 delivered rate | Yes, with injected latency (below) | Yes |
| R1 hint latency, spike questions 3–4, R3 rate and billing limits | No; local numbers are not representative | Yes |

Local setup changes:

- **Realtime.** [supabase_local_acceptance.py](../../../scripts/supabase_local_acceptance.py#L135)
  and the local walkthrough start the stack with `--exclude realtime,...`.
  Phase 2 runs must keep Realtime. Phase 1 runs need no change.
- **Injected latency.** A local round trip is about 1 ms, so the per-token
  cost does not show without help. The benchmark test adds
  `OSHEPHERD_BENCH_RPC_DELAY_MS` (default 100) before each worker RPC, in
  process, so no proxy container is needed. The gateway stays direct, as the
  Edge gateway is next to the database when hosted.

## Acceptance criteria

| ID | Criterion |
| --- | --- |
| B1 | Over the Edge gateway, with a worker round trip of at least 100 ms, the delivered rate is ≥ 90% of the model rate for a 512-token response |
| B2 | V01 exact NDJSON bytes pass on Edge, FastAPI and Redis |
| B3 | V08: with a 2 s injected append delay, worker memory stays bounded and Ollama reading pauses |
| R1 | Delay from append commit to client byte: median ≤ 100 ms, p95 ≤ 350 ms on hosted Pro |
| R2 | V05 passes with hints dropped, duplicated, reordered or never subscribed |
| R3 | V13 at 1, 5, 10 and 25 streams: no rate-limit disconnects on Pro. Messages per streamed job and the Free-plan stream ceiling are recorded |
| R4 | V10: only the gateway credential can join job channels |
| R5 | With hints off, or Realtime absent, behaviour matches phase 1 exactly |

## Out of scope

- **Time to first token.** The worker polls for jobs up to once a second, and
  the gateway calls `backend_info` then `submit_job` first. Sending
  job-available hints to workers needs a worker Realtime client and RLS
  policies. That is a separate plan.
- **Cluster-row lock on every append.** `lock_worker` locks the cluster row
  `FOR UPDATE`, so concurrent streams contend with each other. Review after
  V13.
- **Token content in broadcasts.** This would save one read round trip
  ([implementation.md](implementation.md#L95)), but needs a retention policy
  for `realtime.messages`.
- **A direct worker-to-client path.** See the
  [standalone plan](../standalone/index.md).
