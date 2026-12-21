# Adoption-first CLI onboarding

Updated November 22, 2026. This design records the CLI onboarding scope and its
A1–A5 acceptance criteria. The candidate implements `share`, `invite`, `join`,
provider creation/selection and optional services, plus named client credentials
and worker logging. Use the [documentation index](../../README.md) for current
instructions and the [progress ledger](progress.md) for results. Full hosted,
second-machine and publication acceptance remains incomplete.

The November 15 milestone is specifically local: fresh Docker Supabase,
CLI bootstrap/share, existing Redis-compatible endpoints through the official
Python SDK, and invite/join of another local Ollama server. Use the
[local runbook](../../setup-supabase-local.md). PyPI publication and new endpoint
expansion are out of scope; A5 publication is deferred, not a local acceptance gate.

## Product promise

A user with uv, a running Ollama server and an installed model enters one command
to begin sharing. Guided account consent and explicit resource selection are part
of that command. No repository checkout, handwritten provider JSON, copied Auth
UUID, external installer service or manually assembled environment file should be
required in the finished flow. Ollama/model installation remains a separate choice.

The proposed published entry points are:

```sh
uvx --from 'oshepherd[supabase]' oshepherd share
uvx --from 'oshepherd[supabase]' oshepherd join
```

These are target distribution commands, not instructions to run against the currently published
package. Use the [candidate sharing guide](../../setup-supabase.md) for implemented
commands and remaining prerequisites. Publish a tested version before advertising
the uvx commands as available. uv manages
Python/dependencies; resolve or clearly report any remaining external tooling.

`share` provisions or connects an installation, enrolls this machine, starts its
worker and verifies a bounded real inference request. `join` attaches another
machine to an existing Oshepherd installation using a securely entered one-time
invitation or private invitation file, without provider administrator credentials.
Existing provider projects still need bootstrap; an existing Oshepherd installation
only needs worker enrollment. A worker makes outbound connections: do not expose
Ollama's local port or configure inbound tunnels.

Supabase is the primary broker and Edge is its gateway. Existing Redis commands
remain available as a legacy option and retain their defaults.

## Current authentication decision

For the current hosted milestone, direct HTTPS requests to Supabase and a manually
created personal access token are accepted. `oshepherd share` prompts privately
for the token and stores it in its private operator state for setup/recovery. It
uses the Management API for provisioning, SQL setup and Edge deployment, plus
the project's APIs for Auth and runtime operations; it does not wrap Supabase CLI
commands or inherit a `supabase login` session. The Supabase CLI in the local
walkthrough manages the Docker test environment separately.

Browser-based authentication is planned as a later improvement to `share`.
Choose a supported login integration or OAuth flow, keep manual-token support
for headless use, and validate consent, recovery and credential lifecycle before
advertising it. See the [follow-up plan](next-steps.md#deferred-browser-onboarding).

## Journey and readiness

1. Discover local Ollama and installed models; offer explicit model/server selection.
   Fail usefully when Ollama is unavailable or no model is installed; never download
   a model implicitly.
2. Choose create, use existing provider projects, or join an existing installation.
   Authenticate providers locally with hidden credentials or a verified supported
   login flow. A hosted OAuth application is not a CLI milestone prerequisite.
3. Show the organization/team, project, region, profile and proposed changes. Require
   deliberate selection before writes; work on any plan, including Free, and never
   change billing (decided December 19, 2026; the earlier Free-only check was
   removed). Preserve unrelated resources and reject collisions.
4. Provision project services, migrations, private Storage, cleanup, owner and gateway
   through the shared versioned engine. Persist operation identity before writes;
   reconcile uncertain outcomes instead of duplicating resources on retries.
5. Enroll and start the worker. Keep project/admin credentials in operator state;
   portable worker invitations contain only the minimum enrollment configuration.
6. Report cloud ready, worker connected and inference verified separately. Return
   the authenticated endpoint and a private client configuration path. No success
   message based solely on deployment readiness or an unverified worker task.
7. Explain foreground lifetime and restart. Offer optional service installation only
   when implemented and selected; integrate ongoing Storage cleanup on the operator
   host without transferring its secret to joined machines.

## Ordered implementation slices

| Slice | Deliverable | Acceptance |
| --- | --- | --- |
| A1: join and local discovery | Portable versioned invitation, hidden-code/private-file input, restricted session, Ollama discovery, resumable foreground worker | Second machine has no admin keys; rejects wrong-project/invalid invitations; restart reuses session; errors redact credentials |
| A2: share orchestration | One resumable CLI entry over current install/deploy/enroll/verify engine; initially accepts existing protected operator configuration | Existing configured target reaches actual inference; partial failure resumes with stable identity; no claim of full provisioning yet |
| A3: provider setup | Guided auth/discovery, create/select Supabase projects, owner bootstrap and connection discovery | Fresh account/project and existing-project paths need no handwritten files/UUIDs; bounded readiness; ambiguous creation reconciled; collisions enforced; billing never changed |
| A4: ongoing operation | Integrated worker/maintenance supervision, restart/status, optional service management | Foreground shutdown is clean; cleanup stays active while sharing; reconnect/revocation work; joined workers receive no admin secret |
| A5: distribution and user acceptance | Published pinned package, concise user guide, fresh-machine tests | One uv entry from outside checkout to genuine JSON/NDJSON; repeat on second machine and existing projects; interruptions/upgrades/removal tested |

The October 31 implementation covers A1/A2, A3 provider creation/selection and
Management SQL, A4 foreground supervision/user-service management, and A5 candidate
verification plus an explicitly gated publication workflow. These implementation
claims do not establish fresh hosted, real service-manager or published-package
acceptance. Do not mark A3 complete merely because mocked creation passes.
Keep one evidence ledger and immutable applied migrations. Historical agent
coordination details are recorded in the implementation reports rather than
serving as instructions for future work.

## Security and acceptance boundaries

Invitations are bearer secrets: short-lived, one-use, project-bound, privately
stored, never command arguments, URLs or routine output. Worker state uses existing
private-file/session protection and refresh behavior. Local operator locks and
transactional migration locks remain authoritative. Cloud/project creation needs
durable intent and reconciliation; a lost response is not permission to create
again. Do not weaken resource ownership/adoption checks to simplify onboarding.

Current hosted qualification resources are retired. Local deterministic and
existing isolated local-stack validation may proceed. New live cloud writes need
explicitly selected disposable targets; preserved project-wide secrets must not be
overwritten for a new cluster blindly. Existing authorization does not create a
new target or justify paid upgrades.

The known Edge disconnect failure remains a release gate. CLI usability can
be delivered and tested as experimental independently; it cannot establish hosting
qualification. Hosted OAuth/buttons are a later optional distribution path.
Broader resource/cost measurements and strict cancellation checks remain in
[next steps](next-steps.md), with the unchanged [compatibility matrix](compatibility.md).

## Starting gap and evidence

At adoption-priority approval, the candidate wheel supported separate operator
configure/install/deploy/enroll/login/start commands. Provider adapters and local
installed-wheel lifecycle are tested. Automatic project creation, the combined
share/join journey, automated service setup and a published candidate were missing.
The October 31 candidate extends this with create-or-select Supabase organizations
and projects, documented optional plan verification with explicit fallback
attestation, bounded readiness and durable uncertain-creation reconciliation.
Management SQL reuses the transactional migration engine without a database URL
or external `psql`. Dedicated user services support foreground-verified
share and joined-worker state on macOS/Linux.

The [distribution workflow](experiments/distribution.md) builds and verifies
candidate artifacts and gates explicit experimental publication on prerelease
versions, exact hashes and the protected PyPI environment. `0.1.0rc1`–`rc3`
were published to PyPI as release candidates, and `0.0.25` (December 6, 2026)
is the first stable release with Supabase support. Service-manager operation has local evidence on macOS and containerized
Linux systemd. Fresh hosted creation and clean-machine published-package acceptance
still require their own evidence; validation is recorded in the ledger. Hosted
cancellation remains unqualified.

The [progress ledger](progress.md) records each implemented slice and distinguishes
mocked adapter tests, genuine local inference and fresh hosted acceptance.
