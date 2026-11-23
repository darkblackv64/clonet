"""Tests for database.repositories.deals.get_last_contacted_map.

Built as part of the "how long since I last touched this deal" feature:
`Deal.updated_at` alone understates engagement -- it only moves when the
deal ROW itself changes (a metadata edit, a memory refresh), not when
the user actually chats about it. A deal discussed in chat every day but
not re-synced in a week would otherwise look just as stale as one nobody
has opened at all. This combines Deal.updated_at with the most recent
linked chat_sessions.updated_at (bumped on every message -- see
database.repositories.chat_sessions.touch).
"""

from datetime import datetime
from datetime import timezone
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from uuid import uuid4

from database.repositories.deals import get_last_contacted_map


def _make_deal(updated_at):
    return MagicMock(id=uuid4(), updated_at=updated_at)


class TestGetLastContactedMap:
    async def test_empty_deals_list_returns_empty_map_without_querying(self):
        db = AsyncMock()
        result = await get_last_contacted_map(db, deals=[])
        assert result == {}
        db.execute.assert_not_called()

    async def test_falls_back_to_deal_updated_at_when_no_chat_sessions(self):
        now = datetime(2026, 1, 15, tzinfo=timezone.utc)
        deal = _make_deal(updated_at=now)
        db = AsyncMock()
        db.execute = AsyncMock(return_value=MagicMock(all=lambda: []))
        result = await get_last_contacted_map(db, deals=[deal])
        assert result[deal.id] == now

    async def test_uses_chat_activity_when_more_recent_than_deal_updated_at(self):
        deal_updated = datetime(2026, 1, 1, tzinfo=timezone.utc)
        session_updated = datetime(2026, 1, 10, tzinfo=timezone.utc)
        deal = _make_deal(updated_at=deal_updated)
        db = AsyncMock()
        db.execute = AsyncMock(return_value=MagicMock(all=lambda: [(deal.id, session_updated)]))
        result = await get_last_contacted_map(db, deals=[deal])
        assert result[deal.id] == session_updated

    async def test_prefers_deal_updated_at_when_more_recent_than_chat_activity(self):
        """E.g. the memory was just refreshed, but the last chat about this
        deal was a while ago -- the refresh is the more recent signal."""
        deal_updated = datetime(2026, 1, 10, tzinfo=timezone.utc)
        session_updated = datetime(2026, 1, 1, tzinfo=timezone.utc)
        deal = _make_deal(updated_at=deal_updated)
        db = AsyncMock()
        db.execute = AsyncMock(return_value=MagicMock(all=lambda: [(deal.id, session_updated)]))
        result = await get_last_contacted_map(db, deals=[deal])
        assert result[deal.id] == deal_updated

    async def test_handles_multiple_deals_independently(self):
        deal1 = _make_deal(updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
        deal2 = _make_deal(updated_at=datetime(2026, 1, 5, tzinfo=timezone.utc))
        chattier_activity = datetime(2026, 1, 20, tzinfo=timezone.utc)
        db = AsyncMock()
        db.execute = AsyncMock(return_value=MagicMock(all=lambda: [(deal1.id, chattier_activity)]))
        result = await get_last_contacted_map(db, deals=[deal1, deal2])
        assert result[deal1.id] == chattier_activity
        assert result[deal2.id] == deal2.updated_at
