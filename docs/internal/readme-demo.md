# Recording the two-worker cloud demo

Record one large screen with two terminals. On the left, SSH into **A, the
Linux operator and first worker**. On the right, use **B, your local machine**,
as the second worker. Open the chat app on B for the final shot.

## Before the take

- Start A with a fresh Supabase Free organization and no oshepherd installation.
  The Supabase CLI can already be signed in. The sharing wizard authenticates
  separately with an account personal access token. Create it off camera at
  [Account → Access Tokens](https://supabase.com/dashboard/account/tokens),
  paste it at the hidden prompt, and revoke it after the take.
- Install the same oshepherd candidate globally on A and B with
  `uv tool install --python 3.12 'oshepherd[supabase]==0.1.0rc2'` and check
  `uv tool list` on each. Run the commands from the home directory so
  `.oshepherd/cloud/first-run` lands there. Start Ollama on
  both. Preload `llama3.2:3b` on A and a different chat model on B. Each
  worker shares every installed model; a name on both machines can be served by
  either, so keep B's model unique to show B answering.
- Rehearse the chat app on B against an existing test installation before the
  fresh-account take. If using **LM Studio**, confirm that the chosen integration
  lists models and completes chat through the hosted gateway with a Bearer key.
  Oshepherd exposes Ollama's `/api/tags` and `/api/chat`. The
  [OpenAI-compatible LM Studio plugin](https://lmstudio.ai/nm-z/openai-compat-endpoint)
  expects `/v1/models`, which is outside the documented gateway routes.
  A [generator plugin](https://lmstudio.ai/docs/typescript/plugins/generator)
  could send authenticated Ollama requests to the gateway. A direct LM Studio
  connection is unverified. The
  [Ollama client example](../supabase-client-walkthrough.md#4-send-a-request)
  can check the key and routing independently on B.

## Shot list

1. **Create the network on A.** Open on the terminal and show what the signed-in
   Supabase CLI can see: the Free organization and no projects yet. Each Supabase
   project is one Postgres database, so the project list is the database list.
   Then run `oshepherd share`, select **Create a new Supabase project**, review
   the Free organization and region, and confirm the target. Cut the
   provisioning wait. Capture the readiness messages through **inference verified**.
   Leave this terminal running for the first worker and cleanup.

   ```sh
   supabase orgs list
   supabase projects list
   oshepherd share --state-dir .oshepherd/cloud/first-run \
     --ollama-url http://127.0.0.1:11434
   ```

2. **Test from A.** In a second SSH tab to the Linux host, run the
   [hosted SDK example](../supabase-cloud-walkthrough.md#4-send-requests-through-the-hosted-gateway).
   Show the hosted gateway URL, model list and one answer alongside A's worker
   activity. This is the same endpoint the local chat app will use.

3. **Invite B from A.** Show the command and the resulting filename. Transfer
   only the one-use invitation to B over SSH, off camera.

   ```sh
   oshepherd invite --state-dir .oshepherd/cloud/first-run \
     --name second-worker --output .oshepherd/cloud/first-run/second-worker.invitation.json
   ```

4. **Join on B.** Show `ollama list`, then enroll the physical second machine.
   Capture **Worker connected**. Refresh the gateway model list on A to show
   the new model. Leave B's terminal open for the final shot.

   ```sh
   chmod 600 ~/second-worker.invitation.json
   oshepherd join --invitation-file ~/second-worker.invitation.json \
     --state-dir ~/.local/state/oshepherd/second-worker \
     --ollama-url http://127.0.0.1:11434
   ```

5. **Give the chat app its own application key.** On A, create the key and show its name
   and active status. Copy the client export to B over SSH. Keep its
   contents, the invitation, and Supabase token creation out of the footage.

   ```sh
   oshepherd client create --state-dir .oshepherd/cloud/first-run \
     --name demo-chat --output .oshepherd/cloud/first-run/demo-chat.json
   oshepherd client list --state-dir .oshepherd/cloud/first-run
   ```

6. **Ask locally and show who answered.** With the rehearsed client integration,
   use the export's `gateway_url` and enter its `application_key` off camera.
   Ask “Give me a six-word story about two computers working together” using a
   model available only on Linux. Show A claiming and completing the job beside
   the local chat. Then select B's smaller, unique model and show the next job
   in B's worker terminal. Caption the actual client and any adapter used.

## README cut

Use the split-screen answer as the thumbnail. After reviewing the footage for
credentials and uploading the finished cut, add a linked thumbnail near the
top of the README with the caption **From a fresh Supabase project to a chat
request served by a second machine**. Link the cloud, worker and client
walkthroughs below the video so viewers can repeat the steps.
