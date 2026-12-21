"""Client-side streaming benchmark for one Ollama-compatible URL.

Prints one JSON line per run: time to first token, delivered rate (eval_count
over first-to-last byte), the model's own rate (eval_count / eval_duration)
and gaps between arrivals. Point it at Ollama itself, the Edge gateway or the
FastAPI gateway to compare them. The bearer key, if any, is read from
OSHEPHERD_BENCHMARK_KEY so it stays out of shell history.

    uv run --locked python -m scripts.stream_benchmark --url http://127.0.0.1:11434 --model llama3.2:3b
"""

import argparse
import asyncio
import json
import os
import statistics
import time

import httpx

PROMPT = "Write a long, detailed story about a lighthouse keeper and the sea."


async def measure(client, url, *, model, prompt=PROMPT, num_predict=512, key=None):
    body = {
        "model": model,
        "prompt": prompt,
        "stream": True,
        # The legacy generate default is "json", which ends a story early.
        "format": "",
        "options": {"temperature": 0, "seed": 0, "num_predict": num_predict},
    }
    headers = {"Authorization": "Bearer " + key} if key else {}
    started, first_token, final = time.monotonic(), None, None
    arrivals, pending = [], b""
    async with client.stream(
        "POST", url.rstrip("/") + "/api/generate", json=body, headers=headers
    ) as response:
        response.raise_for_status()
        async for data in response.aiter_raw():
            now = time.monotonic()
            arrivals.append(now)
            *lines, pending = (pending + data).split(b"\n")
            for line in filter(None, lines):
                record = json.loads(line)
                if first_token is None and record.get("response"):
                    first_token = now
                if record.get("done") is True:
                    final = record
    if final is None:
        raise RuntimeError("stream ended without a done record")
    gaps = [b - a for a, b in zip(arrivals, arrivals[1:])] or [0.0]
    span = arrivals[-1] - arrivals[0]
    delivered = final["eval_count"] / span if span else None
    model_rate = final["eval_count"] / (final["eval_duration"] / 1e9)
    return {
        "ttft_s": round(first_token - started, 3) if first_token else None,
        "eval_count": final["eval_count"],
        "model_tok_s": round(model_rate, 1),
        "delivered_tok_s": round(delivered, 1) if delivered else None,
        "delivered_ratio": round(delivered / model_rate, 3) if delivered else None,
        "arrivals": len(arrivals),
        "gap_p50_ms": round(statistics.median(gaps) * 1000, 1),
        "gap_p95_ms": round(sorted(gaps)[int(0.95 * (len(gaps) - 1))] * 1000, 1),
    }


async def main(args):
    async with httpx.AsyncClient(timeout=httpx.Timeout(300, connect=10)) as client:
        for _ in range(args.runs):
            result = await measure(
                client,
                args.url,
                model=args.model,
                prompt=args.prompt,
                num_predict=args.num_predict,
                key=os.environ.get("OSHEPHERD_BENCHMARK_KEY"),
            )
            print(json.dumps({"url": args.url, **result}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", required=True, help="Base URL, without /api.")
    parser.add_argument("--model", required=True)
    parser.add_argument("--prompt", default=PROMPT)
    parser.add_argument("--num-predict", type=int, default=512)
    parser.add_argument("--runs", type=int, default=1)
    asyncio.run(main(parser.parse_args()))
