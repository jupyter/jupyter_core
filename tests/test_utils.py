"""Tests for utils"""

# Copyright (c) Jupyter Development Team.
# Distributed under the terms of the Modified BSD License.
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import threading
import warnings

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


@pytest.mark.skipif(
    not hasattr(asyncio, "set_event_loop_policy"),
    reason="asyncio event loop policy API removed",
)
def test_ensure_event_loop_respects_policy_change():
    class CustomPolicy(asyncio.DefaultEventLoopPolicy):
        pass

    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=DeprecationWarning)
        old_policy = asyncio.get_event_loop_policy()

    loop1 = ensure_event_loop()
    loop2 = None
    try:
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", category=DeprecationWarning)
            asyncio.set_event_loop_policy(CustomPolicy())

        loop2 = ensure_event_loop()
        assert loop2 is not loop1

        async def inner():
            return asyncio.get_running_loop()

        assert run_sync(inner)() is loop2
    finally:
        if loop2 is not None and not loop2.is_closed():
            loop2.close()
        if not loop1.is_closed():
            loop1.close()
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", category=DeprecationWarning)
            asyncio.set_event_loop_policy(old_policy)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-only test")
def test_ensure_event_loop_prefer_selector_loop_on_windows():
    loop1 = ensure_event_loop()
    loop2 = None
    try:
        loop2 = ensure_event_loop(prefer_selector_loop=True)
        assert isinstance(loop2, asyncio.SelectorEventLoop)
        # Subsequent calls without prefer_selector_loop keep reusing the selector loop.
        assert ensure_event_loop() is loop2
    finally:
        if loop2 is not None and not loop2.is_closed():
            loop2.close()
        if not loop1.is_closed():
            loop1.close()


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
