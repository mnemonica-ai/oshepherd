"""Minimal terminal chat with an Oshepherd gateway through the official Ollama SDK.

uv run python examples/supabase_chat.py
Paste the gateway URL and application key from a client export
(`gateway_url` and `application_key`). Type /bye or press Ctrl-D to quit.
"""

from getpass import getpass

import ollama


def main():
    url = input("Gateway URL: ").strip()
    key = getpass("Application key (hidden): ").strip()
    client = ollama.Client(
        host=url, headers={"Authorization": "Bearer " + key}, timeout=145
    )

    models = [item.model for item in client.list().models]
    if not models:
        raise SystemExit("No models are available; start a worker and retry.")
    for number, name in enumerate(models, 1):
        print(f"{number}. {name}")
    model = models[int(input("Model number: ")) - 1]
    print(f"Chatting with {model}. Type /bye to quit.\n")

    messages = []
    while (question := input(">>> ").strip()) != "/bye":
        if not question:
            continue
        messages.append({"role": "user", "content": question})
        answer = ""
        try:
            for chunk in client.chat(model=model, messages=messages, stream=True):
                print(chunk.message.content or "", end="", flush=True)
                answer += chunk.message.content or ""
        except ollama.ResponseError as error:
            # For example model_unavailable when no worker has the model.
            print(f"[error: {error.error}]", end="")
            messages.pop()
        else:
            messages.append({"role": "assistant", "content": answer})
        print("\n")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print()
