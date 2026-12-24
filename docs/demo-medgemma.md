---
title: "Demo: Google MedGemma 2 on Ollama with Supabase"
description: >-
  Video demo: run Google's MedGemma 2 on your personal inference network with
  Ollama and Supabase, streaming at about 70 tokens per second.
image: /assets/oshepherd_medgemma_speed.jpg
---

# Demo: Google MedGemma 2 on your personal inference network, with Supabase

[MedGemma 2](https://research.google/blog/introducing-medgemma-2-our-most-capable-open-model-for-health-ai-developers/)
is Google's open model for health AI developers. In this video it runs in Ollama
on a Linux machine with a 12 GB NVIDIA RTX 3060. A chat app on a laptop reaches
it through a Supabase project that `oshepherd share` created, and the answers
stream back at about 70 tokens per second.

oshepherd turns GPU and CPU machines you aren't using into a personal inference
network: each one runs Ollama, and your apps reach all of their models through
one address. The video uses oshepherd `0.0.26`, which has clearer terminal
output and much faster streaming through Supabase.

<div style="position: relative; width: 100%; max-width: calc(80vh * 1920 / 1080); max-width: calc(80svh * 1920 / 1080); margin: 0 auto; aspect-ratio: 1920 / 1080;"><iframe src="https://app.supademo.com/video/embed/cmy1ohpv70hshqmkdzgecg2hg" title="Oshepherd + Supabase + MedGemma 2 Demo" loading="lazy" allow="autoplay; fullscreen; picture-in-picture; clipboard-write" allowfullscreen style="position: absolute; top: 0; left: 0; width: 100%; height: 100%; border: 0;"></iframe></div>

If the player does not load, [watch the video on Supademo](https://app.supademo.com/video/cmy1ohpv70hshqmkdzgecg2hg).

## What the video shows

1. **The setup wizard.** The terminal shows a finished `oshepherd share` run. It
   used the Supabase CLI's login, created a project, set it up, and checked it
   with a test request.
2. **The model.** `ollama pull medgemma2:latest` has downloaded MedGemma 2 on the
   Linux machine.
3. **The chat app.** [Cherry Studio](https://cherryai.com/) uses its standard
   Ollama provider. Its API host is the Supabase gateway, and its model list
   comes from the connected workers.
4. **A first question.** "Who are you?" goes to MedGemma 2. The worker's terminal
   shows the job being claimed and started, and `nvtop` and Ubuntu's Resources
   monitor show the GPU working.
5. **A clinical case.** MedGemma 2 gets a fictional patient with pneumonia and
   rising troponin, and seven questions about the case. It streams back a
   structured answer with a ranked differential diagnosis.
6. **The speed.** After each answer, Cherry Studio's usage card shows the tokens
   per second.

## A terminal you can read at a glance

The wizard now labels your choices, marks each confirmation with `?`, and shows a
check mark as each step finishes. The worker then prints one short line per
event: the time, what happened, the model, how long it took, and the job.

![Terminal running oshepherd share: the wizard's labelled project and setup steps, green check marks for each finished step, the gateway endpoint, and short worker lines showing chat jobs claimed, started and succeeded for inkling-2-mini and medgemma2](../assets/oshepherd_medgemma_terminal.jpg)

Earlier versions printed each worker event as a line of JSON. The full JSON is
still in the [worker log file](supabase-worker-walkthrough.md#watch-worker-logs),
and in any output you pipe or redirect, so scripts keep working.

## Streaming at the model's speed

Here is MedGemma 2 after answering the clinical case, with Cherry Studio's usage
card open:

![Cherry Studio after MedGemma 2 finished its answer, with the usage card showing 612 input tokens, 3,304 output tokens and 70.2 tokens per second](../assets/oshepherd_medgemma_speed.jpg)

The card shows these numbers for the two answers in the video:

| | "Who are you?" | Clinical case |
| --- | --- | --- |
| Output | 2,553 tokens | 3,304 tokens |
| **Generation speed** | **71.3 tokens/s** | **70.2 tokens/s** |
| Time to first token | 10.5 s | 1.4 s |
| Total time | 46.3 s | 48.5 s |

The generation speed is the output divided by the time after the first token, so
it is the rate at which the answer reached the laptop through Supabase. The first
question took longer to start because Ollama was still loading the model onto the
GPU.

Before `0.0.26`, the worker saved each token to Supabase and waited for the reply
before reading the next one. With a 100 ms round trip, that allowed about 10
tokens per second, however fast the GPU was. Now the worker keeps reading from
Ollama while a write is in progress, and the next write carries everything that
arrived in the meantime.

We measured the change on a local Supabase stack with 100 ms added to each worker
call, using `llama3.2:3b` and 512 tokens:

| | Tokens per second | Share of the model's own speed |
| --- | --- | --- |
| Before | 8.8 | 13% |
| `0.0.26` | 67.2 | 98% |

The fix is in the worker, so upgrade oshepherd on every machine that runs one.
The [progress ledger](plans/supabase/progress.md) has the full measurements.

## What Supabase does here

Supabase connects the chat app to the GPU, and `oshepherd share` sets it up:

- An **Edge Function** is the gateway. It accepts Ollama requests with an
  application key.
- **Postgres** queues the jobs and holds the streamed output.
- **Auth** gives each worker its own restricted identity.
- **Storage** holds larger results.

The worker only makes outbound connections, so the Linux machine needs no open
port or tunnel. In the video, the wizard runs
[Supabase CLI 3](supabase-cli.md) commands, so oshepherd never sees the Supabase
account token.

The model runs on your machine, but **prompts and answers pass through your
Supabase project**. Do not send real patient data unless that project meets the
privacy rules you work under.

## About MedGemma 2

MedGemma 2 is built on Gemma 4 and comes in two sizes. The video uses the smaller
one, E4B, in Ollama's default 4-bit version: a 6.6 GB download that fits on a
12 GB GPU. The larger 26B model targets servers. Google's
[announcement](https://research.google/blog/introducing-medgemma-2-our-most-capable-open-model-for-health-ai-developers/)
covers its tool calling, grounding and benchmarks.

**It is a starting point for developers, not a clinical tool.** Google says its
outputs are not intended to directly inform diagnosis, patient management or
treatment decisions, and need independent verification. The answer in the video
shows why. It first says the patient does not meet the criteria for acute
myocardial infarction, then calls the case a type 2 infarction. It also says the
Fourth Universal Definition allows that diagnosis without ischemia, but the
definition requires evidence of ischemia.

## Run it yourself

Start with one machine, then [add the others](supabase-worker-walkthrough.md) to
the same network. Our [two-worker demo](demo.md) shows how that looks. You need
Python 3.12, uv, Ollama, the [Supabase CLI](supabase-cli.md) and a Supabase
account. Ollama can also run models on a CPU, but more slowly than in the video.

### 1. Install oshepherd and download the model

```sh
uv tool install --python 3.12 'oshepherd[supabase]==0.0.26'
ollama pull medgemma2
```

### 2. Create the Supabase project and start the worker

```sh
supabase login
oshepherd share --state-dir .oshepherd/cloud/first-run
```

Choose **Run Supabase CLI commands**, then **Create a new Supabase project**.
Leave this terminal running, since it is the worker. The `.oshepherd` folder
holds credentials, so keep it private.

### 3. Create a key for the chat app

In another terminal on the same machine, in the same folder:

```sh
oshepherd client create --state-dir .oshepherd/cloud/first-run \
  --name demo-chat --output .oshepherd/cloud/first-run/demo-chat.json
```

The file contains `gateway_url` and `application_key`. Share it the way you would
share a password.

### 4. Chat

In Cherry Studio, open the Ollama provider's settings. Set the API host to
`gateway_url` and the API key to `application_key`, sync the models, and choose
`medgemma2:latest`. Or use `curl`:

```sh
cd .oshepherd/cloud/first-run
GATEWAY=$(jq -r .gateway_url demo-chat.json)
KEY=$(jq -r .application_key demo-chat.json)
curl -sN "$GATEWAY/api/chat" -H "Authorization: Bearer $KEY" \
  -d '{"model": "medgemma2:latest",
       "messages": [{"role": "user", "content": "Who are you?"}]}'
```

## Try it and tell us how it goes

Got computers sitting idle, with a GPU or just a CPU? Connect them with
oshepherd and build your own personal inference network. We'd love to hear what
worked, what didn't, and what you'd like to see next. Share your feedback, ask a
question or report a bug in [GitHub
issues](https://github.com/mnemonica-ai/oshepherd/issues). Every report helps.
Thanks for giving oshepherd a try!
