"""`save_background`/`delete_background` schedule a fire-and-forget
`loop.create_task(...)` with no reference kept anywhere -- found live
(during an unrelated chat test) as a destroyed-task traceback when a
process's event loop closed a moment after one was scheduled. In the
real server this only matters at shutdown: if a deploy/restart lands a
split second after e.g. an OAuth token refresh mid-request, the refresh
is silently lost and the next startup rehydrates the stale credential
from the DB. `wait_for_pending` (awaited from `main.py`'s shutdown) is
the fix -- these tests cover the tracking/wait mechanism itself.
"""

import asyncio

import pytest

from integrations import credentials_store


@pytest.fixture(autouse=True)
def _clear_pending_tasks():
    credentials_store._pending_background_tasks.clear()
    yield
    credentials_store._pending_background_tasks.clear()


class TestTrack:
    async def test_tracked_task_is_added_then_removed_on_completion(self):
        async def noop():
            return None

        task = credentials_store._track(asyncio.ensure_future(noop()))
        assert task in credentials_store._pending_background_tasks
        await task
        # The done-callback runs as a loop callback, not synchronously on
        # await -- give it one tick.
        await asyncio.sleep(0)
        assert task not in credentials_store._pending_background_tasks


class TestWaitForPending:
    async def test_no_pending_tasks_returns_immediately(self):
        await credentials_store.wait_for_pending(timeout=5.0)

    async def test_waits_for_a_slow_pending_task_to_finish(self):
        completed = []

        async def slow():
            await asyncio.sleep(0.05)
            completed.append(True)

        credentials_store._track(asyncio.ensure_future(slow()))
        await credentials_store.wait_for_pending(timeout=5.0)
        assert completed == [True]

    async def test_does_not_hang_past_the_timeout_on_a_stuck_task(self):
        async def stuck():
            await asyncio.sleep(10)

        task = credentials_store._track(asyncio.ensure_future(stuck()))
        await credentials_store.wait_for_pending(timeout=0.05)
        # Didn't raise and didn't block for 10s -- clean up the still-running task.
        task.cancel()
