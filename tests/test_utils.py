"""Tests for utils"""

# Copyright (c) Jupyter Development Team.
# Distributed under the terms of the Modified BSD License.
from __future__ import annotations

import asyncio
import contextvars
import os
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from jupyter_core.utils import (
    _runner_map,
    deprecation,
    ensure_async,
    ensure_dir_exists,
    ensure_event_loop,
    run_sync,
)


def test_ensure_dir_exists():
    with tempfile.TemporaryDirectory() as td:
        ensure_dir_exists(td)
        ensure_dir_exists(os.path.join(str(td), "foo"), 0o777)


def test_deprecation():
    with pytest.deprecated_call():
        deprecation("foo")


async def afunc():
    return "afunc"


def func():
    return "func"


sync_afunc = run_sync(afunc)


def test_run_sync():
    async def foo():
        return 1

    foo_sync = run_sync(foo)
    assert foo_sync() == 1
    assert foo_sync() == 1
    ensure_event_loop().close()

    asyncio.set_event_loop(None)
    assert foo_sync() == 1
    ensure_event_loop().close()

    asyncio.run(foo())

    error_msg = "__foo__"

    async def error():
        raise RuntimeError(error_msg)

    error_sync = run_sync(error)

    def test_error_sync():
        with pytest.raises(RuntimeError, match=error_msg):
            error_sync()

    test_error_sync()

    async def with_running_loop():
        test_error_sync()

    asyncio.run(with_running_loop())


def test_ensure_async():
    async def main():
        assert await ensure_async(afunc()) == "afunc"
        assert await ensure_async(func()) == "func"

    asyncio.run(main())


def test_ensure_event_loop():
    loop = ensure_event_loop()

    async def inner():
        return asyncio.get_running_loop()

    inner_sync = run_sync(inner)
    assert inner_sync() == loop


def test_event_loop_does_not_follow_copied_context_into_thread():
    parent_loop = ensure_event_loop()
    context = contextvars.copy_context()
    with ThreadPoolExecutor(max_workers=1) as executor:
        worker_loop = executor.submit(context.run, ensure_event_loop).result()
    try:
        assert worker_loop is not parent_loop
    finally:
        worker_loop.close()
        parent_loop.close()


def test_event_loop_reused_across_fresh_contexts_in_worker():
    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(contextvars.Context().run, ensure_event_loop).result()
        second = executor.submit(contextvars.Context().run, ensure_event_loop).result()
    try:
        assert second is first
    finally:
        first.close()
        second.close()


def test_run_sync_recovers_from_dead_runner():
    """A runner whose background loop died is replaced instead of failing forever."""

    async def f():
        return 1

    async def main():
        # called with a running loop, so run_sync uses the background task runner
        assert run_sync(f)() == 1
        runner = _runner_map[threading.current_thread().name]
        loop = runner._TaskRunner__io_loop
        loop.call_soon_threadsafe(loop.stop)
        runner._TaskRunner__runner_thread.join(timeout=5)
        assert loop.is_closed()
        assert run_sync(f)() == 1

    asyncio.run(main())
