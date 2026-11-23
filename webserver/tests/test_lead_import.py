"""Tests for services.lead_import — CSV backlog import."""

from datetime import datetime
from datetime import timezone
from unittest.mock import AsyncMock
from unittest.mock import patch
from uuid import uuid4

from database.models import Lead
from services.lead_import import _map_headers
from services.lead_import import _normalize_header
from services.lead_import import _resolve_timezone
from services.lead_import import import_csv


def _fake_lead(**overrides) -> Lead:
    now = datetime.now(timezone.utc)
    defaults = dict(
        id=uuid4(),
        user_id=uuid4(),
        name="Test Lead",
        company_name=None,
        email="test@example.com",
        phone=None,
        source="csv",
        status="new",
        deal_id=None,
        verification=None,
        research=None,
        research_updated_at=None,
        priority_score=None,
        last_contacted_at=None,
        gmail_thread_id=None,
        last_reply_checked_at=None,
        created_at=now,
        updated_at=now,
    )
    defaults.update(overrides)
    return Lead(**defaults)


def _fake_create_many(existing: tuple[str, ...] = ()) -> AsyncMock:
    """Stand-in for leads_repo.create_many: echoes each row back as a Lead,
    except emails listed in `existing` (already in the backlog)."""

    async def _create(db, rows):
        return [
            _fake_lead(email=r["email"], name=r["name"], company_name=r["company_name"])
            for r in rows
            if r["email"] not in existing
        ]

    return AsyncMock(side_effect=_create)


def _rows(mock: AsyncMock) -> list[dict]:
    return mock.call_args.args[1]


class TestNormalizeHeader:
    def test_strips_and_lowercases(self):
        assert _normalize_header("  Email Address  ") == "email address"


class TestMapHeaders:
    def test_maps_exact_canonical_names(self):
        mapping = _map_headers(["name", "company", "email", "phone"])
        assert mapping == {
            "name": "name",
            "company": "company",
            "email": "email",
            "phone": "phone",
        }

    def test_maps_common_synonyms(self):
        mapping = _map_headers(["Full Name", "Account Name", "Work Email", "Mobile"])
        assert mapping["name"] == "Full Name"
        assert mapping["company"] == "Account Name"
        assert mapping["email"] == "Work Email"
        assert mapping["phone"] == "Mobile"

    def test_unrecognized_columns_are_omitted(self):
        mapping = _map_headers(["Notes", "Random Column"])
        assert mapping == {}

    def test_prefers_most_specific_synonym_match_order(self):
        # "email" and "e-mail" both present -- first synonym in the tuple wins.
        mapping = _map_headers(["e-mail", "email"])
        assert mapping["email"] == "email"


class TestImportCsv:
    async def test_imports_valid_rows_and_skips_missing_email(self):
        csv_text = (
            "Name,Email,Company\n"
            "Maria Lopez,maria@acme.com,Acme Corp\n"
            "No Email Here,,SomeCo\n"
        )
        db = AsyncMock()
        with patch("services.lead_import.leads_repo.create_many", _fake_create_many()):
            result = await import_csv(db, user_id=uuid4(), csv_text=csv_text)

        assert result.total_rows == 2
        assert len(result.imported) == 1
        assert result.imported[0].email == "maria@acme.com"
        assert len(result.skipped) == 1
        assert result.skipped[0].reason == "email is empty"
        assert result.duplicates == 0

    async def test_duplicate_email_within_the_same_file_is_counted_not_imported(self):
        csv_text = (
            "Name,Email\n"
            "First,dup@acme.com\n"
            "Second,dup@acme.com\n"
        )
        db = AsyncMock()
        with patch("services.lead_import.leads_repo.create_many", _fake_create_many()):
            result = await import_csv(db, user_id=uuid4(), csv_text=csv_text)

        assert len(result.imported) == 1
        assert result.duplicates == 1

    async def test_repo_returning_none_counts_as_duplicate_against_existing_backlog(self):
        csv_text = "Name,Email\nSomeone,existing@acme.com\n"
        db = AsyncMock()
        with patch("services.lead_import.leads_repo.create_many", _fake_create_many(("existing@acme.com",))):
            result = await import_csv(db, user_id=uuid4(), csv_text=csv_text)

        assert result.imported == []
        assert result.duplicates == 1

    async def test_missing_name_falls_back_to_email_local_part(self):
        csv_text = "Email\nnoname@acme.com\n"
        db = AsyncMock()
        create_mock = _fake_create_many()
        with patch("services.lead_import.leads_repo.create_many", create_mock):
            await import_csv(db, user_id=uuid4(), csv_text=csv_text)

        kwargs = _rows(create_mock)[0]
        assert kwargs["name"] == "noname"

    async def _created_kwargs(self, csv_text):
        create_mock = _fake_create_many()
        with patch("services.lead_import.leads_repo.create_many", create_mock):
            result = await import_csv(AsyncMock(), user_id=uuid4(), csv_text=csv_text)
        return result, create_mock

    async def test_utf8_bom_on_first_header_does_not_hide_the_name_column(self):
        result, create_mock = await self._created_kwargs(
            "\ufeffName,Company,Email\nCy Dan,Foo,cy@foo.com\n"
        )
        assert len(result.imported) == 1
        assert _rows(create_mock)[0]["name"] == "Cy Dan"

    async def test_hyphenated_email_header_is_recognized(self):
        result, _ = await self._created_kwargs(
            "Contact Name,Organisation,E-mail Address\nBo Lee,Zed,bo@zed.com\n"
        )
        assert len(result.imported) == 1 and not result.skipped

    async def test_semicolon_delimited_file_is_parsed(self):
        result, create_mock = await self._created_kwargs(
            "Name;Company;Email\nDee Eve;Bar;dee@bar.com\n"
        )
        assert len(result.imported) == 1
        assert _rows(create_mock)[0]["company_name"] == "Bar"

    async def test_cell_with_two_emails_keeps_the_first(self):
        _, create_mock = await self._created_kwargs(
            'Name,Company,Email\nGus H,Quux,"gus@quux.com; gus2@quux.com"\n'
        )
        assert _rows(create_mock)[0]["email"] == "gus@quux.com"

    async def test_skip_reasons_say_what_is_wrong(self):
        csv_text = (
            "Name,Company,Email,LinkedIn\n"
            "A,Co,not-an-email,\n"
            "B,Co,,https://linkedin.com/in/b\n"
            "C,Co,,\n"
        )
        result, _ = await self._created_kwargs(csv_text)
        assert [s.reason for s in result.skipped] == [
            "invalid email format",
            "only a LinkedIn URL, no email (outreach is email-only for now)",
            "email is empty",
        ]

    async def test_file_without_an_email_column_says_so(self):
        result, _ = await self._created_kwargs("Name,Company\nA,Co\n")
        assert "no email column" in result.skipped[0].reason

    async def test_empty_csv_returns_zero_rows(self):
        db = AsyncMock()
        result = await import_csv(db, user_id=uuid4(), csv_text="")
        assert result.total_rows == 0

    async def test_explicit_timezone_column_is_used(self):
        csv_text = "Name,Email,Timezone\nHiroshi,hiroshi@example.com,Asia/Tokyo\n"
        db = AsyncMock()
        create_mock = _fake_create_many()
        with patch("services.lead_import.leads_repo.create_many", create_mock):
            await import_csv(db, user_id=uuid4(), csv_text=csv_text)
        kwargs = _rows(create_mock)[0]
        assert kwargs["timezone"] == "Asia/Tokyo"

    async def test_falls_back_to_phone_inference_when_no_timezone_column(self):
        csv_text = "Name,Email,Phone\nHiroshi,hiroshi@example.com,+81-3-4567-8901\n"
        db = AsyncMock()
        create_mock = _fake_create_many()
        with patch("services.lead_import.leads_repo.create_many", create_mock):
            await import_csv(db, user_id=uuid4(), csv_text=csv_text)
        kwargs = _rows(create_mock)[0]
        assert kwargs["timezone"] == "Asia/Tokyo"

    async def test_no_timezone_column_and_no_usable_phone_leaves_it_none(self):
        csv_text = "Name,Email\nSomeone,someone@acme.com\n"
        db = AsyncMock()
        create_mock = _fake_create_many()
        with patch("services.lead_import.leads_repo.create_many", create_mock):
            await import_csv(db, user_id=uuid4(), csv_text=csv_text)
        kwargs = _rows(create_mock)[0]
        assert kwargs["timezone"] is None


class TestResolveTimezone:
    def test_valid_explicit_timezone_wins_over_phone(self):
        assert _resolve_timezone("Europe/London", "+81-3-4567-8901") == "Europe/London"

    def test_garbage_explicit_timezone_falls_back_to_phone(self):
        assert _resolve_timezone("Not A Real Zone", "+81-3-4567-8901") == "Asia/Tokyo"

    def test_no_explicit_and_no_phone_returns_none(self):
        assert _resolve_timezone("", None) is None
