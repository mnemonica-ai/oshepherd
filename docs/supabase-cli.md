---
title: "Supabase CLI 3: provisioning without an API token"
description: >-
  How oshepherd uses Supabase CLI 3 to create and set up a Supabase project. You
  sign in with supabase login, and oshepherd never handles your account token.
image: /assets/oshepherd_medgemma_terminal.jpg
---

# Set up Supabase with Supabase CLI 3, without giving oshepherd an API token

Sign in with `supabase login`, then run `oshepherd share`. oshepherd creates and
sets up your Supabase project by running Supabase CLI commands. The CLI keeps
your login, and oshepherd never sees your account token.

```sh
supabase login
oshepherd share
```

```mermaid
sequenceDiagram
    actor You
    participant O as oshepherd
    participant C as Supabase CLI 3
    participant S as Supabase Cloud
    You->>C: supabase login
    C->>S: Sign in
    Note over C: The CLI keeps the login
    You->>O: oshepherd share
    O->>You: Create and set up this project?
    You->>O: Yes
    O->>C: projects create, db query, secrets set, functions deploy
    C->>S: Authenticated requests
    S-->>C: Results
    C-->>O: JSON results, no account token
    O->>You: Inference verified, with your endpoint
```

## What changed

| | With a pasted token | With Supabase CLI 3 |
| --- | --- | --- |
| Sign in | Create a personal access token in the dashboard and paste it | `supabase login` |
| Who calls Supabase | oshepherd, through the Management API | The Supabase CLI |
| Account credential oshepherd saves | A private copy of the token | None, only your choice to use the CLI |
| End oshepherd's account access | Revoke the token in the dashboard | `supabase logout` |

Supabase CLI commands are the default when CLI 3 is installed. They need
oshepherd `0.0.26` or later. Pasting a token still works, and oshepherd can also
read the CLI's saved token each time it needs it; see
[all three options](setup-supabase.md#what-you-need).

## Try it

You need macOS or Linux, Python 3.12, uv, a Supabase account, and Ollama running
with at least one model. The Free plan is enough.

### 1. Install the Supabase CLI and sign in

[Install the CLI as a global command](install.md#install-the-supabase-cli-optional).
oshepherd can't find a copy installed inside a project with npm or pnpm.

```sh
supabase --version   # 3.x
supabase login
```

### 2. Start sharing

```sh
uv tool install --python 3.12 'oshepherd[supabase]==0.0.26'
oshepherd share --state-dir .oshepherd/cloud/first-run
```

Press Enter to accept option 3:

```text
How should oshepherd manage your Supabase account?
1. Paste a Supabase personal access token
2. Reuse the Supabase CLI's saved login token (found in the OS keyring)
3. Run Supabase CLI commands (the CLI keeps its own login and access)
Authorization (1, 2, 3) [3]:
```

Then choose **Create a new Supabase project**, an organization, a region and a
name.

### 3. Approve the changes

oshepherd shows the exact target before it changes anything. The default answer
is No:

```text
Setup target  project <project-ref> · us-east-1 · edge_free
              Organization <organization-id>. Adds an Oshepherd Auth owner,
              schemas, private Storage, schedules, gateway and secrets;
              preserves unrelated resources and rejects collisions.
? Authorize setup on this selected project [y/N]: y
```

When you see **Inference verified**, the gateway is ready. Keep the terminal open
and [send a request](supabase-cloud-walkthrough.md#4-send-requests-through-the-hosted-gateway).

### 4. Check the result with the same CLI

Use the project reference from the previous step:

```sh
supabase projects list
supabase functions list --remote=<project-ref>
supabase db query --remote=<project-ref> --read-only \
  "select name from oshepherd.worker_models"
```

You should see the project, the `ollama` function, and the models your machine
shares.

## The commands oshepherd runs

| Step | Supabase CLI command |
| --- | --- |
| Find your organizations and projects | `orgs list`, `projects list` |
| Create the project | `projects create` |
| Read the project's API keys and API settings | `projects api-keys`, `config pull` |
| Install the database schema and cleanup schedules | `db query --file` |
| Set the gateway's secrets | `secrets set --env-file` |
| Deploy the gateway | `functions deploy ollama` |

[CLI 3](https://supabase.com/changelog/supabase-cli-v3) asks before it changes a
hosted project, and refuses if it can't ask. oshepherd asks you first and passes
`--yes` only after you agree. Once the project exists, every command names it with
`--remote=<project-ref>`, so a project linked in your current folder is never
changed by mistake.

## Good to know

- **Project keys are still saved.** oshepherd keeps the new project's own API keys
  in its private state folder, because it needs them to run the installation.
  They give access to that project, not to your account.
- **Signing out doesn't stop your workers.** Each worker has its own restricted
  identity in the project. To stop or remove an installation, follow
  [uninstall](uninstall.md).
- **The database password is briefly visible.** `supabase projects create` takes
  the generated password as an argument, so other users of the same machine could
  see it in the process list. On a shared machine, create the project in the
  dashboard and select it in the wizard.
- **Regions come from a fixed list.** The CLI has no command that lists them.

## Try it and tell us how it goes

Run `oshepherd share` on one machine, then connect your other unused GPU and CPU
devices to build your own personal inference network. We'd love to hear what
worked, what didn't, and what you'd like to see next. Share your feedback, ask a
question or report a bug in [GitHub
issues](https://github.com/mnemonica-ai/oshepherd/issues). Every report helps.
Thanks for giving oshepherd a try!
