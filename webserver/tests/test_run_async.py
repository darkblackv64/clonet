"""Tests for services.run_async -- the shared replacement for 7 copy-
pasted, independently-buggy `_run_async` implementations.

The bug: every copy created a new event loop on first use in a given
thread and registered it process-wide via `asyncio.set_event_loop(loop)`,
never cleaning up. Since LangChain dispatches sync tools via a shared,
reused worker-thread pool, that loop silently outlived the single call it
was created for and could be picked up by a LATER, unrelated tool call
landing on the same physical thread -- found live as an asyncpg "Future
attached to a different loop" error (and, worse, an indefinite hang) on
the completely unrelated main-thread SQLAlchemy connection pool.
"""

import asyncio
import threading

from services.run_async import run_async


class TestRunAsync:
    def test_runs_a_coroutine_and_returns_its_result(self):
        async def coro():
            return 42

        assert run_async(coro()) == 42

    def test_propagates_exceptions(self):
        async def coro():
            raise ValueError("boom")

        try:
            run_async(coro())
            raised = False
        except ValueError:
            raised = True
        assert raised

    def test_does_not_register_a_loop_for_the_calling_thread(self):
        """The core fix: no lingering `asyncio.set_event_loop` registration
        after the call returns, on any thread."""
        async def coro():
            return None

        def check_no_loop_leak(results: list):
            # A fresh thread has no loop set yet -- this call must not
            # leave one behind after it returns.
            run_async(coro())
            try:
                asyncio.get_event_loop()
                results.append("leaked a loop registration")
            except RuntimeError:
                results.append("clean")

        results: list = []
        t = threading.Thread(target=check_no_loop_leak, args=(results,))
        t.start()
        t.join()
        assert results == ["clean"]

    def test_repeated_calls_on_the_same_thread_each_get_a_fresh_loop(self):
        """Simulates a reused worker thread handling several unrelated
        tool calls in sequence -- each must work independently, with no
        state bleeding from one call to the next."""
        async def coro(n):
            return n * 2

        assert run_async(coro(1)) == 2
        assert run_async(coro(2)) == 4
        assert run_async(coro(3)) == 6

    def test_a_later_call_on_a_thread_that_already_leaked_a_stdlib_loop_still_works(self):
        """Regression guard for the exact failure shape: a thread that
        separately picked up a lingering `asyncio.set_event_loop` from
        unrelated code must not confuse a subsequent run_async call."""
        async def coro():
            return "ok"

        def worker(results: list):
            stale_loop = asyncio.new_event_loop()
            asyncio.set_event_loop(stale_loop)  # simulate the old leak
            results.append(run_async(coro()))

        results: list = []
        t = threading.Thread(target=worker, args=(results,))
        t.start()
        t.join()
        assert results == ["ok"]
