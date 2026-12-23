# Hosted Supabase setup and operations

For a complete first-run example, follow the
[Supabase Cloud walkthrough](supabase-cloud-walkthrough.md). This reference
covers hosted setup, additional workers, services and disablement. For Docker
containers on your machine, use the [local walkthrough](supabase-walkthrough.md).

> **Experimental.** This needs oshepherd `0.0.25` or later.
> Closing a streaming client does not yet reliably cancel the inference behind it,
> so a cancelled request can keep a worker busy until it finishes.

Supabase hosts everything except the models: the API endpoint (a Supabase Edge
Function), the request queue, worker logins and stored results. Ollama stays on
your machines. Each worker connects out to Supabase, so you open no ports and
need no tunnel or server of your own.

```text
Ollama client ──HTTPS──> Supabase Edge Function ──> Supabase database
                                                          ↑ outbound
                                  oshepherd worker ───────┘ ──> local Ollama
```

## What you need

- macOS or Linux.
- oshepherd `0.0.25` installed with `[supabase]`. See
  [Install with Supabase support](install.md#install-with-supabase-support).
- [Ollama](https://ollama.com/download) running, with at least one model pulled.
  oshepherd never downloads models.
- A [Supabase](https://supabase.com) account, and one of three
  ways to let oshepherd manage it (`0.0.25` offers only the first; the other two
  need `0.0.26rc1` or this checkout):
  1. **Paste a personal access token.** Create one under **Account → Access
     Tokens** ([supabase.com/dashboard/account/tokens](https://supabase.com/dashboard/account/tokens))
     and paste it at the hidden prompt. oshepherd keeps a private copy in its
     state directory for setup and recovery.
  2. **Reuse the Supabase CLI's saved token.** Run `supabase login` once.
     oshepherd reads the token the same way the CLI finds it:
     `SUPABASE_ACCESS_TOKEN`, then the OS keyring (macOS Keychain, Linux Secret
     Service), then `~/.supabase/access-token`. On Linux, reading the keyring
     needs `secret-tool` (in Debian and Ubuntu, the `libsecret-tools` package).
     macOS may ask once to allow access to the "Supabase CLI" Keychain item.
  3. **Run Supabase CLI commands (recommended with Supabase CLI 3).**
     [Install the CLI as a global command](install.md#install-the-supabase-cli-optional),
     not through `pnpm` or `npx`, and run `supabase login` once. oshepherd runs
     `supabase` commands and never sees a token, so access stays under the
     CLI's own login and controls.

  Modes 2 and 3 save only the choice, so `supabase logout` also ends
  oshepherd's access. A finished installation restarts without any of them, so
  you can log out or revoke the token afterwards. If a later step needs
  authorization, you are asked again.

No database password, `psql` or hand-written config file is needed.

Supabase's Free plan works too. It has lower limits, for example on how long a
request can run and how many projects you can have; see
[Supabase pricing](https://supabase.com/pricing).

### Moving from a local Docker test

Stop the local gateway and worker with Ctrl-C, then run `supabase stop` from
that local project's directory. Keep Ollama running. For a fresh hosted test
from this checkout, use a separate state directory:

```sh
uv run --locked oshepherd share \
  --state-dir "$PWD/.oshepherd/cloud/first-run"
```

Run this from the repository root. Choose a new dedicated test project in the
wizard below. Do not pass the local `--connection-file`. Your hosted client
configuration will be `.oshepherd/cloud/first-run/client.json`; use that path
with the linked Python example below. Keep this state directory and repeat the same command to resume or recover an interrupted setup.
Pass the same state directory to later operator commands such as `invite`.

## 1. Share this machine

```sh
oshepherd share
```

The command walks you through setup:

1. **Find your models.** The worker shares every model Ollama already has. The
   first test request uses the smallest one that can generate text; pass
   `--model <name>` to test with another. Nothing is downloaded.
2. **Authorize Supabase.** Choose **1** to paste a token, **2** to reuse the
   Supabase CLI's saved token, or **3** to run Supabase CLI commands. All three
   are listed; an option oshepherd can't use shows the reason, such as
   `(disabled: no secret-tool available)`.
3. **Choose a project.** Select an existing one, or create one in an existing or
   new organization. To create one, give it a name and pick a region. Review the
   exact resource name before you confirm; it ends in a unique suffix used for
   recovery. The database password is generated and stored for you.
4. **Authorize setup** on the selected project. oshepherd installs its database
   schema and Edge Function and creates an owner identity for you.
5. **Wait for the readiness messages.** They are, in order: cloud ready, worker
   connected, storage cleanup active, and inference verified. That last message
   shows your endpoint and the path of a private client file:

   ```text
   ✓ Inference verified.
       Endpoint  https://<project-ref>.supabase.co/functions/v1/ollama
       Client    ~/.local/state/oshepherd/share/client.json  (private)
   ```

6. **Leave the terminal open.** This process is the worker, and it also cleans up
   stored results. Ctrl-C stops both, but leaves your cloud resources and other
   workers in place.

To check setup without staying online, use `oshepherd share --check`. It stops
after the first successful request.

To resume after a stop or an interrupted setup, run `oshepherd share` again. It
picks up the saved state in `~/.local/state/oshepherd/share`, or under
`$XDG_STATE_HOME` if set. If a creation request had an uncertain outcome,
oshepherd checks for the existing project instead of creating a second one. Keep
the state directory; deleting it to force a fresh start can leave duplicates. For
a second, separate installation, pass a different `--state-dir`.

## 2. Send a request

Use the Python example in [cloud walkthrough step 4](supabase-cloud-walkthrough.md#4-send-requests-through-the-hosted-gateway).
If you used the default `share` state directory, read
`~/.local/state/oshepherd/share/client.json` instead of the walkthrough's path.
The file supplies the gateway URL and application bearer key.

See the [supported routes](../README.md#use-the-ollama-python-package) and
[protocol limits](../protocol/supabase/v1/README.md#finite-experimental-limits).
The synchronous budget is 135 seconds; larger or longer work uses the separate
asynchronous `/jobs` flow.

## 3. Give another application access

The [client onboarding walkthrough](supabase-client-walkthrough.md) covers the
create/list/revoke commands, credential transfer, Python example and recovery
steps. Give each consuming application its own named key. Pass the same
`--state-dir` used for `share`, or omit it for the default directory.

## 4. Add another inference worker

The [worker onboarding walkthrough](supabase-worker-walkthrough.md) covers the
invite/join commands, private file transfer, verification, restart and invitation
renewal steps. Every worker gets its own restricted session. It does not use a
client application key or need the operator's credentials.

Keep `share` running on the operator machine even when other workers handle the
inference: it runs stored-result cleanup. Its background service can take over.

## Run in the background

Workers write [lifecycle logs](supabase-worker-walkthrough.md#watch-worker-logs)
beside their session file in both foreground and service mode. The file records
job IDs, models, durations and outcomes without prompts, responses or credentials.

After foreground setup works, stop it with Ctrl-C and install a per-user service.
It starts at login and needs no root access. It uses launchd on macOS and systemd
user units on Linux.

```sh
oshepherd service install --kind share --state-dir ~/.local/state/oshepherd/share
oshepherd service status
oshepherd service stop
oshepherd service start
oshepherd service uninstall
```

The example uses the default operator directory. If you followed the cloud
walkthrough, use your installation's `.oshepherd/cloud/first-run` directory instead
(prefer its absolute path for a service). Services require an installed package,
not a checkout; follow [installation](install.md#install-with-supabase-support).

On a joined machine, use `--kind join --state-dir ~/.local/state/oshepherd/worker`.
For more than one service on a machine, give each a `--name`.

Uninstalling a service removes only its service definition. Your cloud resources,
credentials and worker state stay in place, so `oshepherd share` or `join` still
works in the foreground. On Linux, the service runs only while you are logged in,
unless you enable lingering yourself (`loginctl enable-linger`).

## Stop, disable and remove

| Goal | Command |
| --- | --- |
| Pause this worker | Ctrl-C, or `oshepherd service stop` |
| Disable the installation: refuse new requests, cancel running work, revoke its keys | `oshepherd supabase uninstall --connection-file ~/.local/state/oshepherd/share/connection.json --state-dir ~/.local/state/oshepherd/share` |
| Remove everything | Disable it as above, then delete the project in the Supabase dashboard |

Disabling keeps the data, schema and Edge Function in the project. A disabled
installation cannot be re-enabled; use a new `--state-dir` to set up again.

## Advanced: an existing operator configuration

If you already have a prepared operator connection file, skip the wizard:

```sh
oshepherd share --connection-file /private/path/connection.json \
  --state-dir /private/path/operator
```

A first run with a prepared connection also needs `--owner-subject`, the Supabase
Auth user ID to own the installation. `--provider-file` selects a gateway deployment
adapter. A connection without a database URL can apply its schema through the
Management API with `--database-provider-file`. Pass the same connection and
state options to `invite`. The [operator runbook](plans/supabase/experiments/operator-lifecycle.md)
covers the separate `oshepherd supabase` commands: upgrade, key rotation and
worker revocation.

## Known issues

- **546 `WORKER_LIMIT`:** Supabase can stop the Edge gateway when it has used up
  its CPU time across many or long requests. Retry the request. See the [known issue](plans/supabase/next-steps.md#known-issue-edge-cpu-limit-546-worker_limit).
- **Closing a stream doesn't stop the job:** through the Edge gateway, inference
  keeps running after the client disconnects, until Supabase's runtime reports
  disconnects. The persistent FastAPI gateway cancels correctly.

## Status

See the [progress ledger](plans/supabase/progress.md) for current implementation,
manual test feedback and remaining qualification gates.
