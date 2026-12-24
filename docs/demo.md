---
title: "Demo: Inkling and Gemma on two Ollama workers with Supabase"
description: >-
  Video demo: Thinking Machines Lab's Inkling 2 Mini and Google's Gemma 2B on two
  Ollama workers, with one chat app and one Supabase gateway.
image: /assets/oshepherd_demo.png
---

# Demo: Thinking Machines Inkling 2 Mini and Google Gemma 2B on two Ollama workers, through one Supabase gateway

One Supabase Cloud project and two machines, each running its own Ollama models.
A Linux GPU host serves Thinking Machines Lab's Inkling 2 Mini
(`inkling-2-mini:ora`), and a laptop serves Google's Gemma 2B (`gemma:2b`). A
chat app sends every request to the same hosted gateway, and whichever worker
has the selected model handles the request.

<div style="position: relative; width: 100%; max-width: calc(80vh * 1920 / 1080); max-width: calc(80svh * 1920 / 1080); margin: 0 auto; aspect-ratio: 1920 / 1080;"><iframe src="https://app.supademo.com/video/embed/cmxchc4il0it0qme23elcvnls" title="oshepherd demo: Thinking Machines Inkling 2 Mini and Google Gemma 2B on two Ollama workers with Supabase" loading="lazy" allow="autoplay; fullscreen; picture-in-picture; clipboard-write" allowfullscreen style="position: absolute; top: 0; left: 0; width: 100%; height: 100%; border: 0;"></iframe></div>

If the player does not load, [watch the video on Supademo](https://app.supademo.com/video/cmxchc4il0it0qme23elcvnls).

See also our newer [MedGemma 2 demo](demo-medgemma.md), with clearer terminal
output and faster streaming.

## What the video shows

| Machine | Role | In the video |
| --- | --- | --- |
| **A**: Linux host with an NVIDIA GPU | Operator and first worker | With the network already created, runs `oshepherd share` to start its worker. GPU activity in `nvtop` shows when A runs inference |
| **B**: a laptop | Second worker and chat client | Runs `oshepherd join` and the chat app. Its worker log shows the jobs it runs |

1. **A joins.** `oshepherd share` starts serving A's local models to the network
   through the broker, in this case Supabase.
2. **B joins.** `oshepherd join` starts serving B's local models.
3. **Workers in the database.** The `workers` and `worker_models` tables in
   Supabase list both workers and their models.
4. **Models available.** A `curl` request to the gateway's `/api/tags`
   (`...supabase.co/functions/v1/ollama/api/tags`) lists the models from every
   worker.
5. **Inference on B.** A `curl` request to `/api/chat` asks `gemma:2b`, which
   only B has, and shows the answer. B's worker log shows the job being claimed
   and completed.
6. **Inference on A.** A `curl` request to `/api/chat` asks `inkling-2-mini:ora`,
   which only A has, and shows the answer. `nvtop` and Ubuntu's Resources monitor
   show A's GPU working while the model runs.
7. **A chat client.** [Cherry Studio](https://cherryai.com/) opens with the
   gateway URL and application key already configured. Refreshing its model
   list makes the models from both workers available.
8. **A plain assistant.** A new assistant with no system prompt or instructions
   uses `gemma:2b` by default, through an Ollama provider that points to the
   Supabase gateway.
9. **Chatting with both models.** A question to `gemma:2b` is answered, then the
   model is switched to `inkling-2-mini:ora` for more questions. Each request is
   served by the worker that has the model. The same `/api/chat` endpoint and
   application key serve both models, and the chat app cannot tell which machine
   answered.

## Run it yourself

You need two machines with Python 3.12, uv and Ollama, and a Supabase account.
The Free plan is enough for this demo. Give each machine a different chat model.
When both machines have a model with the same name, either one can serve it.

### 1. Install oshepherd on both machines

```sh
uv tool install --python 3.12 'oshepherd[supabase]==0.0.26'
oshepherd --version
ollama pull inkling-2-mini   # on A, listed as inkling-2-mini:latest
ollama pull gemma:2b         # on B
```

### 2. Create the hosted installation on A

Run `supabase login` first, or create a Supabase personal access token. See
[Cloud walkthrough, step 1](supabase-cloud-walkthrough.md#1-create-an-organization-and-authorize-oshepherd).
Choose how oshepherd manages Supabase (paste a token, reuse the CLI's token, or
[run CLI commands](supabase-cli.md)), then choose
**Create a new Supabase project**.

```sh
oshepherd share --state-dir .oshepherd/cloud/first-run
```

Leave this terminal running, since it is A's worker. To send a test request, see
[step 4 of the cloud walkthrough](supabase-cloud-walkthrough.md#4-send-requests-through-the-hosted-gateway).

The `.oshepherd` folder holds the state of the connection between the worker
and the Supabase database, including credentials. Keep it private.

### 3. Invite and join B

On A:

```sh
oshepherd invite --state-dir .oshepherd/cloud/first-run \
  --name second-worker --output .oshepherd/cloud/first-run/second-worker.invitation.json
```

Copy only the invitation file to B. It is B's credential, so share it the way
you would share a password, for example through a password manager. Then, on B:

```sh
chmod 600 ~/second-worker.invitation.json
oshepherd join --invitation-file ~/second-worker.invitation.json \
  --state-dir ~/.local/state/oshepherd/second-worker \
  --ollama-url http://127.0.0.1:11434
```

Leave this terminal running, since it is B's worker. The
[worker onboarding walkthrough](supabase-worker-walkthrough.md) covers
verification and [following worker logs](supabase-worker-walkthrough.md#watch-worker-logs).

### 4. Create a key for the chat app

On A, create an application key for a client. Any client can use it: `curl`, a
chat app, or a Python script using the official `ollama` package.

```sh
oshepherd client create --state-dir .oshepherd/cloud/first-run \
  --name demo-chat --output .oshepherd/cloud/first-run/demo-chat.json
oshepherd client list --state-dir .oshepherd/cloud/first-run
```

Copy `demo-chat.json` to the machine running the chat app. It contains
`gateway_url` and `application_key`. Keep it private, and share it through a
password manager as well.

### 5. Chat

Set the chat app's Ollama server to `gateway_url`. Send `application_key` as
`Authorization: Bearer <key>`. The app needs to support a custom Ollama host and
custom headers. Choose A's model, then B's model, and watch each worker's
terminal. To check routing without a chat app, run the
[Python client example](supabase-client-walkthrough.md#4-send-a-request)
or `curl` directly:

```sh
GATEWAY=$(jq -r .gateway_url demo-chat.json)
KEY=$(jq -r .application_key demo-chat.json)
curl -s "$GATEWAY/api/tags" -H "Authorization: Bearer $KEY" | jq '.models[].name'
curl -s "$GATEWAY/api/chat" -H "Authorization: Bearer $KEY" \
  -d '{"model": "gemma:2b", "stream": false,
       "messages": [{"role": "user", "content": "Why is the sky blue?"}]}' | jq
```

### 6. Clean up

To stop the demo, remove its cloud project, or start over, follow
[uninstall](uninstall.md).

## Try it and tell us how it goes

This demo connects two machines, but you can keep going. Add the GPU and CPU
devices you aren't using and build your own personal inference network. We'd
love to hear what worked, what didn't, and what you'd like to see next. Share
your feedback, ask a question or report a bug in [GitHub
issues](https://github.com/mnemonica-ai/oshepherd/issues). Every report helps.
Thanks for giving oshepherd a try!
