# Supabase next steps

Updated December 12, 2026. Supabase is the primary broker and shipped for the
first time in `0.0.25` on PyPI (December 6, 2026). Redis remains a supported
legacy option. The Edge profile stays `qualified: false` until the known CPU issue
is understood and the backlogged disconnect fix is done.

## Done since November 22

- **Releases.** `0.1.0rc1`–`rc3` went to PyPI as candidates, then `0.0.25` as the
  first stable release with Supabase support. See the
  [ledger](progress.md#december-6-release-0025).
- **Model-name routing.** Workers share every installed Ollama model; jobs route
  by model name, and a job whose model left Ollama is requeued. Responses omit
  null fields the way Ollama does.
- **Physical second machine and hosted installation** (previous steps 1 and 2,
  main path). The user reports a real hosted installation with two machines,
  shown on the [demo page](../../demo.md). The rest of the hosted lifecycle
  matrix moved to step 3.
- **Supabase CLI authorization** (previous step 5). `share` offers three
  modes: paste a token, reuse the CLI's saved token, or run Supabase CLI
  commands. See the [ledger](progress.md#december-12-supabase-authorization-modes).

## 1. Finish hosted and operational qualification

The main hosted path works with two machines. Still unverified on a fresh hosted
project: interrupted and resumed setup, repeat installation, key rotation,
revocation, overlapping-version upgrades, and both authorization modes (CLI
login and pasted token). Measure cloud readiness separately from worker
readiness and inference.

The bounded hosted load, Auth refresh, worker recovery, size boundaries and
paused-reader checks already have historical evidence. Remaining measurements
include sustained server backpressure, gateway memory and CPU per worker,
Redis-relative latency, provider invocation/resource ceilings and account
quota/cost headroom. Keep four-active-job caller limits and enrolled worker
capacity while testing. Repeat relevant Python/Deno and real-model checks after
material changes.

## Known issue: Edge CPU limit (546 `WORKER_LIMIT`)

A fresh local rerun on December 12 failed exactly as in November: 13 of 13
first-worker checks passed, including System One, then the joined worker's first
`generate` returned 546 `WORKER_LIMIT` after `CPU time soft limit reached` and
`hard limit reached` on the same reused isolate. Cleanup passed. A rerun on
Supabase CLI 3.6.0 with Edge runtime v1.81.0 failed the same way. Details are in
the [ledger](progress.md#december-12-local-rerun-on-0025).

What is known:

- The local CLI (2.116) creates the function worker with `forceCreate: false`,
  `cpuTimeSoftLimitMs: 1000`, `cpuTimeHardLimitMs: 2000` and `policy =
  "per_worker"`, so one isolate's CPU budget covers every request it serves.
- Supabase's [hosted limits](https://supabase.com/docs/guides/functions/limits)
  also count the 2-second CPU limit "per worker", and a worker "can serve
  multiple requests". This is therefore a likely hosted risk under sustained
  traffic, not a local-only artifact. The two-machine hosted demo was light
  enough to stay under it.
- The gateway polls `read_updates` every 250 ms while a request waits. Measured
  in plain Deno with a mock PostgREST, the gateway uses about 2 ms of process CPU
  per poll, about 8 ms per second of waiting. That explains slow accumulation,
  but not the roughly 1 second of CPU the joined stage burned in 5 seconds with
  one `generate` in flight.

Decision (December 12, 2026): record it as a known issue and investigate
later, or sooner if users report 546 responses. User guides list it under
troubleshooting. When investigating, log CPU per request inside the real local
Edge runtime during the
acceptance sequence. Find what spends CPU in the joined stage (a loop that keeps
running after its request ended, runtime overhead per fetch, or polling) before
changing anything. Likely fixes, in order of preference: stop whatever is
spinning, back off polling while a job is queued or loading a model, then
wait on the server side (one RPC per several seconds instead of four per
second). Keep the declared provider envelope; longer client timeouts or retries
that hide 546 responses do not count as a fix. Re-run primary, joined and
restarted stages with real System One included.

## Backlog: stream-disconnect cancellation (waiting on Supabase)

Both local Edge and earlier hosted probes can finish SQL work as `succeeded`
after the HTTP reader closes. The [signal investigation](experiments/disconnect-signals.md)
found the runtime keeps pulling the response stream after the client leaves, and
fires `request.signal` only after the stream ends. Keep the strict assertion:

```sh
uv run --locked pytest -q tests/integration/supabase/test_edge.py \
  -k first_record --tb=short
```

A December 12 review of edge-runtime releases through v1.81.0 (December 4,
2026) found no change for client disconnects. Open upstream pull requests #798
and #799 abort the request signal only when the 150-second idle timeout cuts a
request. A fix inside the current HTTP/NDJSON contract is not available while
the runtime gives no disconnect signal.

Decision (December 12, 2026): keep the contract and wait for Supabase. Implement
the fix when an edge-runtime release, and the hosted platform, fire
`request.signal` or cancel the response stream promptly when the client leaves.
Check new edge-runtime releases for this, then rerun the strict test below
before changing the gateway. Until then, document the limit; the persistent
FastAPI gateway already cancels correctly on the same Supabase backend.

Acceptance requires an actual reader closing after a nonterminal record, SQL
becoming `cancelled`, the worker stopping its upstream read and resources being
released within the tested bound. Normal completion must stay successful, and
accepted async jobs must survive submission disconnect. Persistent FastAPI's
socket cancellation does not qualify the Edge proxy.

## Deferred: browser onboarding

Browser-based Supabase authorization for `share` (OAuth consent, denial,
interruption, expiry, revocation, private storage), and acceptance of the local
OAuth installer on a hosted callback domain. Not a priority: the CLI login reuse
covers interactive users, and pasted tokens cover headless use.

## Not adopted: Supabase Python SDK v3

The [official SDKs announcement](https://supabase.com/blog/official-supabase-sdks)
(December 11, 2026) ships Python `supabase` v3 as an alpha (`pip install --pre
supabase`, Python 3.12+, httpx). It covers Auth, PostgREST, Storage, Functions
and Realtime, but not the Management API, which is what setup uses. oshepherd's
own clients add bounded responses, retry rules and redaction that the SDK would
not replace. Revisit when v3 is stable, starting with worker Auth sessions and
Storage uploads.
