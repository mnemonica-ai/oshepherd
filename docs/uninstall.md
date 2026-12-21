# Uninstall oshepherd and start from scratch

Use this guide to remove one worker machine, to remove a whole Supabase
installation, or to clear a machine before a fresh `oshepherd share`. Each step
removes one layer. Stop after the step that reaches your goal.

In the examples, `STATE` is the installation's state directory. That is the
`--state-dir` you passed to `share` or `join`. If you left it out, it is
`~/.local/state/oshepherd/share` for `share` and
`~/.local/state/oshepherd/worker` for `join`, or the same folders under
`$XDG_STATE_HOME` if that variable is set.

## 1. Stop the worker

Press Ctrl-C in the terminal running `oshepherd share` or `oshepherd join`.

## 2. Remove the background service

Skip this step if you never ran `oshepherd service install`.

```sh
oshepherd service status
oshepherd service uninstall
```

If you installed the service with `--name <name>`, pass the same `--name` to
both commands. This removes only the service definition. Your state and cloud
resources stay in place. Remove services **before** you uninstall or upgrade the
oshepherd package. Otherwise the service keeps trying to start a program that
has gone or changed.

## 3. Revoke access in the cloud

Run these commands on the operator machine, the one that ran `oshepherd share`.

To remove only one joined worker, revoke its session. Use the name you gave to
`oshepherd invite`:

```sh
oshepherd supabase revoke-worker --name second-worker \
  --connection-file STATE/connection.json --state-dir STATE
```

To shut down the whole installation, disable it. It refuses new requests,
cancels running work and revokes every worker session and client key:

```sh
oshepherd supabase uninstall \
  --connection-file STATE/connection.json --state-dir STATE
```

A disabled installation cannot be re-enabled. Its data, schema and Edge
Function stay in the Supabase project.

## 4. Delete the Supabase project

To remove everything from Supabase, delete the project in the
[Supabase dashboard](https://supabase.com/dashboard) under
**Project settings → General → Delete project**. If oshepherd created an
organization just for this installation, you can delete that too.

When you delete the project, step 3 isn't needed: everything in it goes with
it.

## 5. Delete local state

Once the cloud installation is disabled or deleted, the local state is no longer
useful. Delete the directories that exist on this machine:

| Path | Created by |
| --- | --- |
| `~/.local/state/oshepherd/` | Default `share` and `join` state, and service records under `services/` |
| `$XDG_STATE_HOME/oshepherd/` | Default `share` and `join` state when `XDG_STATE_HOME` is set; service records stay under `~/.local/state` |
| `.oshepherd/` in the directory you ran the walkthroughs from | Walkthrough state such as `.oshepherd/cloud/first-run` |
| Any other `--state-dir` you passed | That installation's state |

```sh
rm -rf ~/.local/state/oshepherd ~/.oshepherd
```

The second path assumes you ran the walkthroughs from your home directory.
Adjust it if you ran them from somewhere else.

**Don't delete the state of an installation that still exists in the cloud.**
It holds the only copy of the operator credentials. Without them, a new
`oshepherd share` cannot resume that installation, and it can create a
duplicate project.

## 6. Remove the oshepherd package

```sh
uv tool uninstall oshepherd
```

If you installed with pip, delete the virtual environment instead, for example
`rm -rf ~/.venvs/oshepherd`.

## 7. Optional: log out of the Supabase CLI

If you authorized setup through the Supabase CLI and don't use it for anything
else:

```sh
supabase logout
```

Keep the login if you plan to run `oshepherd share` again with the Supabase CLI
authorization options. If you pasted a personal access token instead, you can
revoke it under **Account → Access Tokens** in the dashboard.

## Start from scratch

To set up again on a clean machine, follow
[installation](install.md#install-with-supabase-support), then run
`oshepherd share`. To keep an existing installation and add a second one beside
it, skip this guide and pass a new `--state-dir` to `oshepherd share` instead.
