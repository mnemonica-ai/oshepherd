"""Streamed output is appended in self-clocked batches without changing bytes."""

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from oshepherd.backends.supabase.client import RpcError
from oshepherd.backends.supabase.worker import STREAM_BUFFER_BYTES, SupabaseWorker
from oshepherd.common.protocol import CHUNK_BYTES, record_bytes


def claim(max_output_bytes=64 * 1024 * 1024):
    now = datetime.now(timezone.utc)
    return {
        "job_id": str(uuid4()),
        "attempt_id": str(uuid4()),
        "execution_deadline": (now + timedelta(seconds=30)).isoformat(),
        "max_output_bytes": max_output_bytes,
        "request": {
            "type": "generate",
            "payload": {"model": "m", "prompt": "p", "stream": True},
        },
    }, now.isoformat()


class FakeRpc:
    def __init__(self, delay=0.0, fail_on_seq=None):
        self.calls, self.delay, self.fail_on_seq = [], delay, fail_on_seq

    async def rpc(self, name, request):
        self.calls.append((name, request))
        if name == "append_output":
            if request["seq"] == self.fail_on_seq:
                raise RpcError("backend_unavailable")
            await asyncio.sleep(self.delay)
        return {}

    def appends(self):
        return [r for n, r in self.calls if n == "append_output"]


def records(count, text="token", done=True):
    items = [{"response": f"{text}{i}", "done": False} for i in range(count)]
    return items + ([{"response": "", "done": True}] if done else [])


def worker(rpc, items, *, tick=False):
    async def iter_records(operation, payload):
        for item in items:
            if tick:
                await asyncio.sleep(0)
            yield item

    instance = SupabaseWorker(rpc, SimpleNamespace(iter_records=iter_records))
    instance.session = {"session_id": str(uuid4()), "generation": 1}
    return instance


def expected_bytes(items):
    return b"".join(record_bytes(item) for item in items)


def delivered(rpc):
    appends = rpc.appends()
    assert [a["seq"] for a in appends] == list(range(1, len(appends) + 1))
    for a in appends:
        assert hashlib.sha256(a["content"].encode()).hexdigest() == a["checksum"]
        assert 0 < len(a["content"].encode()) <= CHUNK_BYTES
    finish = [r for n, r in rpc.calls if n == "finish_job"]
    final = "".join(finish[0]["final_chunks"]) if finish else ""
    return ("".join(a["content"] for a in appends) + final).encode(), finish


@pytest.mark.parametrize("delay,tick", [(0.05, True), (0.0, False), (0.0, True)])
def test_batched_stream_keeps_bytes_and_sequence(delay, tick):
    items = records(200)
    rpc = FakeRpc(delay)
    outcome = asyncio.run(worker(rpc, items, tick=tick)._execute(*claim()))
    data, finish = delivered(rpc)
    assert outcome == ("job_succeeded", None)
    assert data == expected_bytes(items)
    assert len(finish) == 1 and rpc.calls[-1][0] == "finish_job"
    if delay:
        assert len(rpc.appends()) < 200


def test_slow_append_batches_and_pauses_reading():
    items = records(2000, text="x" * 1000)
    rpc = FakeRpc(0.05)
    seen = {"read": 0, "worst": 0}

    async def iter_records(operation, payload):
        for item in items:
            await asyncio.sleep(0)
            acked = sum(len(a["content"].encode()) for a in rpc.appends()[:-1])
            seen["worst"] = max(seen["worst"], seen["read"] - acked)
            seen["read"] += len(record_bytes(item))
            yield item

    instance = worker(rpc, [])
    instance.executor.iter_records = iter_records
    assert asyncio.run(instance._execute(*claim())) == ("job_succeeded", None)
    data, _ = delivered(rpc)
    assert data == expected_bytes(items)
    assert len(rpc.appends()) < 2000
    # Read but unacknowledged output: the buffer plus one in-flight batch.
    assert seen["worst"] <= 2 * (STREAM_BUFFER_BYTES + 2 * 1024)


def test_multibyte_text_across_chunk_boundary_and_large_record():
    items = [
        {"response": "é" * (CHUNK_BYTES // 2 + 7), "done": False},
        {"response": "a" * (CHUNK_BYTES * 3), "done": False},
        {"response": "€😀" * 5000, "done": False},
        {"response": "", "done": True},
    ]
    rpc = FakeRpc(0.01)
    asyncio.run(worker(rpc, items, tick=True)._execute(*claim()))
    data, _ = delivered(rpc)
    assert data == expected_bytes(items)


@pytest.mark.parametrize(
    "items,limit,code",
    [
        (records(5, done=False), None, "incomplete_upstream_output"),
        (records(50), 300, "output_too_large"),
    ],
)
def test_reader_error_keeps_durable_records_and_fails(items, limit, code):
    rpc = FakeRpc()
    job = claim(limit) if limit else claim()
    outcome = asyncio.run(worker(rpc, items)._execute(*job))
    assert outcome == ("attempt_failed", code)
    assert not any(n == "finish_job" for n, _ in rpc.calls)
    assert rpc.calls[-1][0] == "fail_attempt"
    data, _ = delivered(rpc)
    assert data and expected_bytes(items).startswith(data)


def test_append_error_cancels_reader_and_stays_ambiguous():
    read = []

    async def endless(operation, payload):
        while True:
            read.append(1)
            await asyncio.sleep(0)
            yield {"response": "t", "done": False}

    rpc = FakeRpc(0.01, fail_on_seq=2)
    instance = SupabaseWorker(rpc, SimpleNamespace(iter_records=endless))
    instance.session = {"session_id": str(uuid4()), "generation": 1}

    async def run():
        with pytest.raises(RpcError):
            await instance._execute(*claim())
        count = len(read)
        await asyncio.sleep(0.05)
        assert len(read) == count  # The reader is gone, not still reading Ollama.

    asyncio.run(run())
    assert [n for n, _ in rpc.calls].count("fail_attempt") == 0


def stalled(closed, *, error=None):
    async def iter_records(operation, payload):
        try:
            for i in range(3):
                yield {"response": f"t{i}", "done": False}
            if error:
                raise error
            await asyncio.Event().wait()
        finally:
            closed.set()

    return iter_records


def test_execution_deadline_fails_and_closes_upstream():
    closed, rpc = asyncio.Event(), FakeRpc()
    instance = worker(rpc, [])
    instance.executor.iter_records = stalled(closed)
    job, now = claim()
    job["execution_deadline"] = (
        datetime.fromisoformat(now) + timedelta(seconds=0.3)
    ).isoformat()
    assert asyncio.run(instance._execute(job, now)) == (
        "attempt_failed",
        "execution_expired",
    )
    assert closed.is_set()
    assert rpc.calls[-1][0] == "fail_attempt"


def test_heartbeat_stop_cancels_reader_and_closes_upstream():
    closed, rpc = asyncio.Event(), FakeRpc()
    instance = worker(rpc, [])
    instance.executor.iter_records = stalled(closed)

    async def run():
        task = asyncio.create_task(instance._execute(*claim()))
        while not rpc.appends():
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.wait_for(closed.wait(), 1)

    asyncio.run(run())
    assert not any(n in ("finish_job", "fail_attempt") for n, _ in rpc.calls)


def test_upstream_disconnect_keeps_read_records_and_requeues():
    closed, rpc = asyncio.Event(), FakeRpc(0.01)
    instance = worker(rpc, [])
    instance.executor.iter_records = stalled(closed, error=httpx.ReadError("gone"))
    outcome = asyncio.run(instance._execute(*claim()))
    assert outcome == ("attempt_failed", "upstream_unavailable")
    data, finish = delivered(rpc)
    assert not finish and data == expected_bytes(records(3, text="t", done=False))
    assert rpc.calls[-1][1]["retryable"] is True
