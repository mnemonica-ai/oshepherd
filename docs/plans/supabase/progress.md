# Supabase progress ledger

Updated December 23, 2026. This ledger summarizes the retained Supabase
evidence. Supabase is the primary documented broker and shipped in `0.0.25` on
PyPI; Redis remains available with its existing CLI defaults. The Edge profile is
not production-qualified (`qualified: false`).

## Current implementation

| Area | Delivered | Remaining |
| --- | --- | --- |
| Broker | Postgres jobs, leases/generations, bounded output, Auth worker identities, private Storage results and cleanup | Wider cost/resource qualification |
| Gateway | Edge routes for the existing Redis endpoint set; optional persistent FastAPI with Supabase | Reliable reader-disconnect cancellation through Edge |
| Local setup | Fresh Docker stack, CLI configure/install/create-owner, repeat installation and real SDK inference | Joined-worker stage passed December 23 without System One; rerun with it |
| Worker onboarding | `share`, private `invite`, `join`, session refresh/restart, every installed model shared and routed by name; user-reported hosted two-machine use | Hosted lifecycle matrix |
| Client onboarding | Named application keys, private export, local registry, independent revocation; user-reported remote-client success | Broader hosted lifecycle qualification |
| Hosted setup | Organization/project create/select, Management SQL, owned Edge deployment and recovery; authorization by pasted token, the CLI's saved token or Supabase CLI commands | Resume, rotation, revocation and upgrade on a fresh hosted project |
| Operations | Doctor, migrations, rotation, worker revocation, disablement, maintenance, user services, console/private rotating worker logs | Full hosted upgrade/resource matrix |
| Packaging | Hash-verified wheel assets; `0.1.0rc1`–`rc3` candidates and `0.0.25` on PyPI | — |
| Browser installer | Local OAuth/control service and fault tests | Hosted OAuth/callback/installer acceptance |

## December 23 local rerun for 0.0.26

`share` and the worker console now print short readable lines on a terminal; the
log file and redirected output keep the JSON events. The disposable acceptance
workflow passed with Supabase CLI 3.6.0, `llama3.2:3b` and `embeddinggemma`,
without a System One model: first worker, joined worker, joined-worker restart
and a resumed `share`. The joined worker did not hit the Edge CPU limit seen on
December 12. The new wizard output has only been tested against a simulated
Management API, not a hosted project.

## December 19 hosted rerun on 0.0.26rc1

The user reported a fresh hosted installation on Linux with `0.0.26rc1` and
Supabase CLI 3.7.0, authorized with option 3 (Supabase CLI commands). `share`
created a new project in an existing organization and reached cloud ready, worker
connected, storage cleanup and inference verified (`llama3.2:3b`). The user then
invited a second worker and created a client key, and chat requests worked. This
is user-reported manual functional success, not the complete hosted matrix.

Findings and changes after this run:

- A CLI installed per project through `pnpm` is not on `PATH`, so option 3 was
  unavailable until the CLI was installed as a global command. The install guide
  now documents a global install, and the wizard lists every authorization option,
  showing why a disabled one is unavailable (for example, no `secret-tool`).
- Decision: oshepherd no longer checks or asks about the organization's billing
  plan. Paid organizations work; the Free plan has lower Edge limits.
- The disconnect-cancellation warning now prints once, in plain words.
- A new [uninstall guide](../../uninstall.md) covers removal and starting over.

## December 12 local rerun on 0.0.25

A fresh `scripts.supabase_local_acceptance` run with `--decision-model tev1:4b`
on the `0.0.25` source (Supabase CLI 2.116.0) passed installation, repeat
installation and all 13 first-worker checks, including System One and async
jobs. On the joined worker, the first `generate` returned HTTP 546
`WORKER_LIMIT`. The Edge log records `CPU time soft limit reached` and then
`CPU time hard limit reached` on one isolate, followed by supervisor cancellation.
Cleanup passed. The private report is
`.oshepherd/local/acceptance-0.0.25-20261212/report.json`.

This repeats the November 15 failure, so the model-routing changes did not cause
it. A third run the same day on Supabase CLI 3.6.0 (Edge runtime v1.81.0) gave
the same result: the stack, installation and first worker passed, the joined
worker hit `CPU time soft limit` then `hard limit`, and cleanup passed. CLI 3 is
otherwise compatible with the local runner. Report:
`.oshepherd/local/acceptance-cli3-20261212/report.json`. The local CLI creates the worker with `forceCreate: false`,
`cpuTimeSoftLimitMs: 1000`, `cpuTimeHardLimitMs: 2000` and `policy =
"per_worker"`. Supabase's hosted limits page also counts CPU "per worker". A
plain-Deno measurement of the gateway (mock PostgREST, 250 ms polling) gave about
2 ms of process CPU per poll. That doesn't account for the roughly 1 second the
joined stage used in 5 seconds; see [next steps](next-steps.md#known-issue-edge-cpu-limit-546-worker_limit).

## December 12 Supabase authorization modes

`oshepherd share` offers three ways to manage the Supabase account:

1. **Pasted token** (unchanged): `edge-provider.json` keeps
   `{"organization_id", "access_token"}`.
2. **Supabase CLI's saved token:** read the way the CLI does
   (`SUPABASE_ACCESS_TOKEN`, then the OS keyring entry with service `Supabase CLI`
   and account = profile, default `supabase`, then
   `<SUPABASE_HOME or ~/.supabase>/access-token`), then direct HTTPS.
3. **Supabase CLI commands** (CLI 3+): every Management call becomes a
   `supabase` command (`orgs`, `projects`, `functions`, `secrets`, `db query`,
   `config pull`) with `--output-format json --agent no`, plus `--yes` for hosted
   changes that oshepherd already confirmed. oshepherd never sees a token.

Modes 2 and 3 save `{"organization_id", "authorization": "supabase-cli-token" |
"supabase-cli-commands"}` and resolve the login on every use, so `supabase
logout` ends oshepherd's access. Gaps in mode 3: no billing-plan command (the
operator confirms Free), a fixed region list, the database password passed to
`projects create` as an argument, and no bundle-only deploy. The Edge deployment
therefore records the bundle hash from `functions list` after deploying, and
adoption of an existing function needs mode 1 or 2. Secrets and SQL go through
private temporary files, never arguments. The CLI's v3 JSON wraps lists
(`{"projects": [...], "message": ...}`) and errors
(`{"_tag": "Error", "error": {"code", "message"}}`); oshepherd never echoes
either. The local CLI was upgraded to 3.6.0 for this work, and the pinned
toolchain moved from 2.116.0 to 3.6.0.

Hosted check, December 12: `oshepherd share --check` in mode 3 created a new
Free project in `sa-east-1`, installed the schema through `db query`, deployed
the gateway through `functions deploy` with secrets set from a private env file,
connected a worker and verified real `gemma:2b` inference through Edge. A restart
reused the saved mode without prompts and did not redeploy (function version 1).
The first run stopped after creation with
`creation_outcome_unresolved_retry_later_without_new_state`: the new project was
not yet listed when setup checked. Rerunning with the same state directory
resumed correctly. This race exists in every mode; setup asks for the retry.
Mode 2's real Keychain read has not been run.

## December 6 release 0.0.25

`0.0.25` is the first stable PyPI release with Supabase support, after the
`0.1.0rc1`–`rc3` candidates. Changes since November 22: workers share every
installed model and jobs route by model name; a job whose model left Ollama is
requeued; worker responses omit null fields like Ollama does; CLI `--version`.
The release commit records a verified-wheel check against a fresh local stack:
`share`, `invite`, `join`, `client create` and `client list`, two Ollama servers
with one model each, `/api/tags` listing both, and `/api/chat` routed to the right
worker as JSON and as a stream through the `ollama` client. A wrong key returned
401. The user also reports a real hosted installation with two machines.

## November 22 manual walkthrough feedback

The user reported the local Docker walkthrough working and subsequently
reported the cloud setup flow working after being guided to let `oshepherd share`
create a project in a Free organization. The conversation does not include a
captured hosted acceptance report or a per-endpoint/restart result list. Record
this as user-reported manual functional success, without treating it as proof of
the complete hosted, second-machine, recovery, upgrade or resource matrix.

The documentation now provides separate [local](../../supabase-walkthrough.md)
and [cloud](../../supabase-cloud-walkthrough.md) examples. Known Edge cancellation
and CPU-limit gates remain open; package version and qualification are unchanged.

The user also reported successful remote-client onboarding using the new named
client credentials. This is manual functional feedback; remote-worker onboarding
and the complete hosted acceptance matrix remain separate checks. Dedicated
[client](../../supabase-client-walkthrough.md) and
[worker](../../supabase-worker-walkthrough.md) onboarding walkthroughs are available.

After worker lifecycle logging was added, the user reported the changes working
in their setup. Logs now include job claims, starts and classified outcomes,
with private rotating files. This feedback does not specify a new full
multi-worker acceptance run or close the previously observed Edge resource gate.

## November 22 offline verification

Revision `0f2633e` added named client credentials and the onboarding guides;
its offline suite passed 551 tests. Revision `3e25ccf` added worker lifecycle
logging; the same command passed **572 tests**, including redaction, outcome
classification, file permissions and rotation checks:

```sh
uv sync --locked --extra supabase --extra installer
uv run --locked pytest -q tests/contracts tests/test_systemone.py
```

The run had one existing FastAPI/Starlette deprecation warning. These are
service-free checks, not a new Docker or hosted acceptance run.

## Fresh local CLI and Python SDK acceptance

On November 15, the local harness started new uniquely named Docker Supabase
projects with empty databases. It copied gateway sources only, then installed
all schema through `oshepherd supabase install --create-owner`. Repeat install
preserved identity and keys. The runner used the real Edge/Auth/SQL/Storage path
and the official Ollama Python package against actual local Ollama.

The first worker passed generate/chat JSON and streaming, legacy embeddings,
model inventory/show/ps, version and health. A second actual Ollama server joined
through a private invitation. The first worker stopped, SQL confirmed work was
owned by the joined worker, and checks passed again after its saved-session
restart. Joined state did not contain operator credentials.

The original local run had 12 checks per stage. Following an explicitly
authorized refresh of `tev1:4b`, actual System One inference passed directly and
through Supabase: **13 checks per stage**, across primary, joined and restarted
workers. The refreshed model can return a valid typed decision with zero output
tokens. `nimble:latest` was not refreshed and is not part of this success claim.
Manual `--serve` mode also passed; its own stack and processes were cleaned up.

These were two servers on one host using shared model files. The subprocesses
ran outside the checkout using its editable installation. This is neither
physical second-machine acceptance nor published-package acceptance.

Private ignored reports are under `.oshepherd/local/`:

- `acceptance-20261115-c/report.json`: original local endpoint run.
- `acceptance-20261115-manual/report.json`: manual serving and cleanup.
- `acceptance-20261115-systemone/report.json`: real System One, 13 checks per stage.
- `systemone-refresh-direct-20261115.json`: direct refreshed-model check.

The implementation supports the SDK's legacy embeddings `prompt` alias while
retaining canonical `input` and its precedence. Workers advertise System One
when a model declares `decision`. Local connection import binds the selected
loopback ports and local administrator; Edge uses the containers' injected
internal URL/key. These fixes do not establish new hosted administrator privileges.

See [local acceptance](../../setup-supabase-local.md) and the
[walkthrough](../../supabase-walkthrough.md).

## Branch cleanup follow-up

At the November 15 cleanup revision, **545 offline Python tests** passed, along with a clean
source archive/wheel build, hash verification and isolated installed CLI checks.
The manifest contains only `edge_free`, still `qualified: false`. Shared runtime
pins moved to `requirements/runtime.txt` and match the locked export.

A fresh real-model rerun at `.oshepherd/local/supabase-only-acceptance/report.json`
passed installation and the first worker, including System One. On the joined
worker, the System One request returned HTTP 503. The Edge log explicitly records
CPU soft/hard limits and supervisor cancellation of `/v1/systemone`. The runner
recorded failure and successfully cleaned up its stack. No Edge source, SQL
migration or inference worker code changed in this branch cleanup. This failed
rerun remains separate from the earlier 13-check passes; the broader runtime
resource envelope is still unqualified.

A second fresh rerun without System One,
`.oshepherd/local/supabase-only-standard-acceptance/report.json`, again passed
installation and the first worker, then failed on joined-worker generate with
HTTP 546 `WORKER_LIMIT`. Its Edge log records the same CPU soft/hard limits and
supervisor cancellation. Cleanup passed. Neither latest run reached the
joined-worker restart stage. The repeated CPU limit is an open local runtime
qualification issue, not a successful full smoke test for this revision.

## Local-first validation of candidate r3

The October 31 candidate added guided creation/selection, Free verification or
explicit fallback attestation, Management SQL without a private database URL or
`psql`, and per-user services. Local testing covered real macOS launchd and
containerized Linux systemd service lifecycles and fresh-stack Management SQL.
Services require a verified installed package rather than an editable checkout.

The Management transport reuses transactional migrations, locks, immutable
history and drift checks. Local tests cover interrupted creation reconciliation,
owner/bootstrap recovery and credential redaction. They do not replace a live
fresh-project wizard run. See [CLI onboarding](cli-onboarding.md) and
[its evidence](experiments/cli-onboarding.md).

## Earlier Supabase acceptance

The October hosted work used an explicitly selected isolated Free project.
Real Ollama inference, route fixtures, exact NDJSON, authenticated metadata and
private signed downloads passed. The synchronous application deadline was
measured near 135 seconds; accepted async work completed after more than 400
seconds. These measure application behavior, not every platform ceiling.

Independent checks also covered 1,000 jobs, actual Auth expiry/refresh and saved
sessions, generation fencing after restart, no retry after durable output,
incomplete EOF, explicit cancellation, silence/heartbeat behavior, expiry and
maintenance. Request/output boundaries and a paused reader passed after a
bounded upload-drain fix. Exact Edge measurements and limitations remain in
[hosted qualification](experiments/hosted-qualification.md) and
[independent acceptance](experiments/independent-acceptance.md).

The actual Edge adapter passed adoption, upgrade, authenticated health and repeat
reconciliation. Reviewed removal passed with simulated loss of the acknowledgement
after a real provider DELETE. The cluster is disabled and its gateway removed;
retained data, shared schedules and project-wide secrets were preserved. Those
retired credentials and receipts must not be reused blindly.

The installed-wheel local lifecycle passed configure, repeat install/upgrade,
enrollment/login, API/worker startup, doctor, real JSON/NDJSON, worker restart,
key rotation, revocation and repeated disablement. That run used a new cluster
in an existing local project; the November harness separately proved a fresh
local database.

## December 21 streaming latency, phases 0 and 1

Phases 0 and 1 of the [streaming latency plan](streaming-latency.md) are
implemented. The worker now batches streamed output: one `append_output` is in
flight, and the next carries everything Ollama produced meanwhile.

Measured locally on an Apple M2 Pro with `llama3.2:3b`, 512 tokens,
`temperature: 0`. Only the worker's RPCs had 100 ms added per call; the
gateways stayed direct. Source:
`OSHEPHERD_REAL_OLLAMA_MODEL=llama3.2:3b uv run --locked pytest -s tests/integration/supabase/test_stream_benchmark.py`.

| Target | Model rate | Before (per-token appends) | After (batched appends) |
| --- | --- | --- | --- |
| Ollama directly | 67–68 tok/s | 67.9 tok/s (100%) | 67.5 tok/s (100%) |
| Edge gateway | 68 tok/s | 8.8 tok/s (12.9%), 461 arrivals | 67.2 tok/s (98.5%), 65 arrivals |
| FastAPI gateway | 66 tok/s | 8.9 tok/s (13.4%), 513 arrivals | 65.9 tok/s (99.8%), 74 arrivals |

B1 (≥ 90% of the model rate) passes on both gateways locally, and a rerun
gave 97.4% (Edge) and 99.3% (FastAPI). Arrival gap p95 stays about 265 ms on
both, which is the 250 ms gateway poll that phase 2 addresses.

- **Worker round trip.** The median of 20 `heartbeat_and_claim` calls,
  without the added delay, was 10.3 ms (Edge run) and 7.5 ms (FastAPI run)
  on the local stack.
- **B3.** With a 2 s delay on `append_output` and about 736 KB of streamed
  output (`test_slow_append_bounds_memory_and_pauses_reading`), output read
  but not yet acknowledged peaked at 526,000 bytes, under the bound of two
  256 KiB buffers plus one record. The job succeeded in 14 appends instead of
  about 700. The test now delays only the first append, which is enough to
  fill the buffer and keeps the test to a few seconds.
- **Not measured yet:** B1 and the worker round trip on a hosted project.

## Verification history

Counts are snapshots of their respective source revisions, not cumulative totals.

| Date/scope | Evidence |
| --- | --- |
| October 14 deterministic/local combined selection | 429 passes; one known strict Edge disconnect failure; two model cases deselected |
| October 14 installed-wheel lifecycle and owned Edge removal | Passed; see independent acceptance |
| November 15 local CLI/SDK implementation | 573 offline Python passes; 50 Deno passes; three selected real Edge route/SDK integration passes |
| November 15 real-model fresh-stack acceptance | 13 checks per stage with System One; joined-worker routing and restart verified; cleanup passed |
| November 15 Supabase-focused branch cleanup | 545 offline Python tests pass after removing the separate hosting adapter's tests; Edge and Redis contract coverage retained |
| November 22 named clients (`0f2633e`) | 551 offline Python tests pass; user reports successful remote-client onboarding |
| November 22 worker logs (`3e25ccf`) | 572 offline Python tests pass; user reports successful manual use |
| December 6 `0.0.25` release | Verified wheel, two-worker model routing on a fresh local stack; user-reported hosted two-machine installation |
| December 12 real-model fresh-stack rerun | First worker 13/13 with System One; joined worker 546 on the Edge CPU limit; cleanup passed |
| December 12 Supabase authorization modes | 589 offline Python tests pass |
| December 21 batched stream writes | 661 contract and local Supabase integration tests pass with `llama3.2:3b`, including B1, B3 and byte-exact batched output through Edge and FastAPI. Two fail the same way without the change: the known strict Edge disconnect test and a Supabase CLI version check |
| December 23 readable terminal output | 588 offline Python tests pass; local integration with CLI 3.6.0 has the known strict Edge disconnect failure and one timeout under parallel load that passed on rerun; fresh-stack acceptance passed |

## Open qualification gates

Reader-disconnect cancellation is still failing through local and hosted Edge.
The hosted signal probe observed the abort only after stream completion; SQL
correctly refused to overwrite the completed terminal state. Keep the strict
regression and `qualified: false`. The persistent Python gateway's working
socket cancellation is separate evidence.

The Edge CPU limit fails the joined-worker stage of the local acceptance run,
and hosted Edge counts CPU per worker too. The hosted lifecycle matrix (resume,
rotation, revocation, upgrades), broader performance/resource/cost bounds and
hosted OAuth remain open. API expansion beyond the existing Redis endpoint set
is deferred. Follow [next steps](next-steps.md).
