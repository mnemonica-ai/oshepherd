"""Streaming latency checks B1 and B3 on the local stack.

B1 is opt-in, as it needs a real model: set OSHEPHERD_REAL_OLLAMA_MODEL. Only
the worker's RPCs get OSHEPHERD_BENCH_RPC_DELAY_MS (default 100) of added
round trip; gateways stay direct, as a hosted Edge gateway sits next to the
database. It prints scripts.stream_benchmark metrics for Ollama and the
gateway, and the worker's measured heartbeat_and_claim round trip.
"""

import asyncio
import json
import os
import statistics
import time

import httpx
import pytest

from oshepherd.backends.supabase.worker import STREAM_BUFFER_BYTES
from oshepherd.common.protocol import normalize_request, record_bytes
from scripts.stream_benchmark import measure
from tests.support.fake_ollama import Scenario
from .edge_harness import edge_lifecycle
from .harness import queue_harness
from .test_fastapi import gateway, socket_server
from .test_worker import running_worker, upstream

OLLAMA = "http://127.0.0.1:11434"
MODEL = os.environ.get("OSHEPHERD_REAL_OLLAMA_MODEL")
DELAY = int(os.environ.get("OSHEPHERD_BENCH_RPC_DELAY_MS", "100")) / 1000


def slow_link(worker):
    rpc, heartbeats = worker.rpc.rpc, []

    async def delayed(name, *args, **kwargs):
        await asyncio.sleep(DELAY)
        started = time.monotonic()
        try:
            return await rpc(name, *args, **kwargs)
        finally:
            if name == "heartbeat_and_claim":
                heartbeats.append(time.monotonic() - started)

    worker.rpc.rpc = delayed
    return heartbeats


@pytest.mark.skipif(not MODEL, reason="Explicit installed model required")
@pytest.mark.parametrize("target", ["edge", "fastapi"])
def test_gateway_stream_keeps_model_rate(local_connection, target):
    async def run():
        async with httpx.AsyncClient(timeout=300) as client:
            direct = await measure(client, OLLAMA, model=MODEL)
            if target == "edge":
                async with edge_lifecycle(local_connection, ollama_url=OLLAMA) as (
                    h,
                    url,
                    worker,
                    _,
                ):
                    heartbeats = slow_link(worker)
                    result = await measure(client, url, model=MODEL, key=h.keys[0])
            else:
                async with queue_harness(local_connection, workers=1) as h:
                    async with running_worker(h, None, upstream_url=OLLAMA) as (
                        worker,
                        _,
                    ):
                        heartbeats = slow_link(worker)
                        async with socket_server(gateway(h), 55326):
                            result = await measure(
                                client,
                                "http://127.0.0.1:55326",
                                model=MODEL,
                                key=h.keys[0],
                            )
        print(json.dumps({"target": "ollama", **direct}))
        assert heartbeats, "No worker heartbeat_and_claim timings were recorded"
        rtt = statistics.median(heartbeats[:20]) * 1000
        print(json.dumps({"target": target, "rpc_delay_ms": DELAY * 1000, **result}))
        print(
            json.dumps(
                {
                    "worker_heartbeat_rtt_ms": round(rtt, 1),
                    "calls": min(20, len(heartbeats)),
                }
            )
        )
        assert result["eval_count"] == direct["eval_count"]
        assert result["delivered_ratio"] >= 0.9, "B1: gateway below 90% of model rate"

    asyncio.run(run())


def test_slow_append_bounds_memory_and_pauses_reading(local_connection):
    """B3: during a 2 s append, the worker stops reading instead of buffering.

    Only the first append is slow: one stall is enough to fill the buffer, and
    the rest of the stream then drains quickly.
    """
    items = [{"model": "fixture", "response": "x" * 1000, "done": False}] * 700
    items.append({"model": "fixture", "response": "", "done": True})
    expected = b"".join(record_bytes(item) for item in items)
    body = expected.decode()
    app = upstream({"/api/generate": Scenario.from_json({"body_utf8": body})})

    async def run():
        async with queue_harness(local_connection, workers=1) as h:
            async with running_worker(h, app) as (worker, task):
                seen = {"read": 0, "acked": 0, "worst": 0, "appends": 0}
                records, rpc = worker.executor.iter_records, worker.rpc.rpc

                async def counted(*args):
                    async for record in records(*args):
                        unacked = seen["read"] - seen["acked"]
                        seen["worst"] = max(seen["worst"], unacked)
                        seen["read"] += len(record_bytes(record))
                        yield record

                async def slow(name, request, **kwargs):
                    if name == "append_output" and not seen["appends"]:
                        await asyncio.sleep(2)
                    response = await rpc(name, request, **kwargs)
                    if name == "append_output":
                        seen["acked"] += len(request["content"].encode())
                        seen["appends"] += 1
                    return response

                worker.executor.iter_records, worker.rpc.rpc = counted, slow
                submission = h.submission(
                    request=normalize_request(
                        "generate",
                        {"model": "fixture", "prompt": "hello", "stream": True},
                    )
                )
                job = await h.admin.rpc("submit_job", submission)
                async with asyncio.timeout(30):
                    while True:
                        assert not task.done(), "Worker stopped unexpectedly"
                        page = (await h.read(submission, job))["jobs"][0]
                        if page["state"] not in ("queued", "running"):
                            break
                        await asyncio.sleep(0.5)
        print(json.dumps({"b3_worst_unacked_bytes": seen["worst"], **seen}))
        assert page["state"] == "succeeded"
        assert (
            page["last_seq"] == seen["appends"] + 1
        )  # finish_job adds the final record
        assert seen["acked"] + len(record_bytes(items[-1])) == len(expected)
        # Without the pause the reader would take all 700 KB during the first append.
        assert seen["worst"] <= 2 * STREAM_BUFFER_BYTES + 2 * 1024 < len(expected)

    asyncio.run(run())


@pytest.mark.parametrize("target", ["edge", "fastapi"])
def test_batched_chunks_reach_client_byte_exact(local_connection, target):
    """B2 under batching: chunks hold many records and split them mid-line."""
    items = [
        {"model": "fixture", "response": f"token-{i}-" + "y" * (i % 300), "done": False}
        for i in range(2000)
    ]
    items.append({"model": "fixture", "response": "", "done": True, "eval_count": 2000})
    expected = b"".join(record_bytes(item) for item in items)
    app = upstream(
        {"/api/generate": Scenario.from_json({"body_utf8": expected.decode()})}
    )
    request = {"model": "fixture", "prompt": "hello", "stream": True}

    def slow_first_append(worker):
        rpc, records, sizes, read = worker.rpc.rpc, worker.executor.iter_records, [], []

        async def slow(name, body, **kwargs):
            if name == "append_output":
                if not sizes:
                    await asyncio.sleep(1)  # Let a large batch build up.
                sizes.append(len(body["content"].encode()))
            return await rpc(name, body, **kwargs)

        async def recorded(*args):
            async for record in records(*args):
                read.append(record)
                yield record

        worker.rpc.rpc, worker.executor.iter_records = slow, recorded
        return sizes, read

    async def fetch(client, url, key):
        async with client.stream(
            "POST",
            url + "/api/generate",
            headers={"Authorization": "Bearer " + key},
            json=request,
        ) as response:
            assert response.status_code == 200
            return await response.aread()

    async def run():
        async with httpx.AsyncClient(timeout=60) as client:
            if target == "edge":
                async with edge_lifecycle(local_connection, app=app) as (
                    h,
                    url,
                    worker,
                    _,
                ):
                    sizes, read = slow_first_append(worker)
                    body = await fetch(client, url, h.keys[0])
            else:
                async with queue_harness(local_connection, workers=1) as h:
                    async with running_worker(h, app) as (worker, _):
                        sizes, read = slow_first_append(worker)
                        async with socket_server(gateway(h), 55326):
                            body = await fetch(
                                client, "http://127.0.0.1:55326", h.keys[0]
                            )
        # The executor normalizes upstream records; batching must not touch them.
        assert len(read) == len(items) and len(body) == len(expected)
        assert body == b"".join(record_bytes(record) for record in read)
        assert len(sizes) < 100 and max(sizes) > 60 * 1024  # Batched, full chunks.

    asyncio.run(run())
