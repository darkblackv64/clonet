"""Regression tests for the Gmail/Calendar/Drive "not connected" bug.

Each of these tools used to keep its own module-level credentials cache,
keyed by whatever `user_id` the LLM happened to pass (almost always the
default placeholder "default"). That cache was never hydrated from the DB
and never matched the real authenticated user, so the tool reported "not
connected" even for an account that genuinely was connected — and stayed
broken after reconnecting, since the new credentials also landed under the
wrong key. The fix routes all three through `google_auth_manager`, whose
`get_credentials` resolves the real user id via
`credentials_store.resolve_user_id` regardless of what the LLM passed.
"""

from unittest.mock import MagicMock
from unittest.mock import patch

from integrations.calendar.tools import get_calendar_service
from integrations.calendar.tools import set_user_credentials as calendar_set_user_credentials
from integrations.drive.tools import get_drive_service
from integrations.drive.tools import set_user_credentials as drive_set_user_credentials
from integrations.gmail.tools import get_gmail_service
from integrations.gmail.tools import set_user_credentials as gmail_set_user_credentials


def _valid_creds():
    return MagicMock(valid=True)


def _invalid_creds():
    return MagicMock(valid=False)


class TestGetGmailService:
    def test_returns_none_when_google_auth_manager_has_no_credentials(self):
        with patch("integrations.gmail.tools.google_auth_manager.get_credentials", return_value=None):
            assert get_gmail_service("default") is None

    def test_returns_none_when_credentials_are_invalid(self):
        with patch(
            "integrations.gmail.tools.google_auth_manager.get_credentials",
            return_value=_invalid_creds(),
        ):
            assert get_gmail_service("default") is None

    def test_builds_service_when_credentials_are_valid(self):
        with (
            patch(
                "integrations.gmail.tools.google_auth_manager.get_credentials",
                return_value=_valid_creds(),
            ),
            patch("integrations.gmail.tools.build", return_value="gmail-service") as build_mock,
        ):
            service = get_gmail_service("default")
        assert service == "gmail-service"
        build_mock.assert_called_once()
        assert build_mock.call_args[0][0] == "gmail"

    def test_passes_through_whatever_user_id_it_was_given(self):
        """The real resolution (default -> real UUID) happens inside
        `google_auth_manager.get_credentials` via `resolve_user_id` — this
        tool just has to call it with the service name and forward the id,
        not try to resolve anything itself."""
        with patch(
            "integrations.gmail.tools.google_auth_manager.get_credentials",
            return_value=None,
        ) as get_creds_mock:
            get_gmail_service("default")
        get_creds_mock.assert_called_once_with("gmail", "default")

    def test_set_user_credentials_delegates_to_google_auth_manager(self):
        creds = _valid_creds()
        with patch("integrations.gmail.tools.google_auth_manager.store_credentials") as store_mock:
            gmail_set_user_credentials("some-user-id", creds)
        store_mock.assert_called_once_with("gmail", "some-user-id", creds)


class TestGetCalendarService:
    def test_returns_none_without_credentials(self):
        with patch("integrations.calendar.tools.google_auth_manager.get_credentials", return_value=None):
            assert get_calendar_service("default") is None

    def test_builds_service_when_valid(self):
        with (
            patch(
                "integrations.calendar.tools.google_auth_manager.get_credentials",
                return_value=_valid_creds(),
            ),
            patch("integrations.calendar.tools.build", return_value="calendar-service") as build_mock,
        ):
            service = get_calendar_service("default")
        assert service == "calendar-service"
        assert build_mock.call_args[0][0] == "calendar"

    def test_set_user_credentials_delegates_to_google_auth_manager(self):
        creds = _valid_creds()
        with patch("integrations.calendar.tools.google_auth_manager.store_credentials") as store_mock:
            calendar_set_user_credentials("some-user-id", creds)
        store_mock.assert_called_once_with("calendar", "some-user-id", creds)


class TestGetDriveService:
    def test_returns_none_without_credentials(self):
        with patch("integrations.drive.tools.google_auth_manager.get_credentials", return_value=None):
            assert get_drive_service("default") is None

    def test_builds_service_when_valid(self):
        with (
            patch(
                "integrations.drive.tools.google_auth_manager.get_credentials",
                return_value=_valid_creds(),
            ),
            patch("integrations.drive.tools.build", return_value="drive-service") as build_mock,
        ):
            service = get_drive_service("default")
        assert service == "drive-service"
        assert build_mock.call_args[0][0] == "drive"

    def test_set_user_credentials_delegates_to_google_auth_manager(self):
        creds = _valid_creds()
        with patch("integrations.drive.tools.google_auth_manager.store_credentials") as store_mock:
            drive_set_user_credentials("some-user-id", creds)
        store_mock.assert_called_once_with("drive", "some-user-id", creds)


class TestRevokedRefreshToken:
    """`invalid_grant` on refresh must read as "not connected", not crash the tool.

    The raw RefreshError used to escape `get_gmail_service`, so the draft
    tool failed with an opaque "unexpected: invalid_grant" and the chat never
    offered the connect popup (which keys off the "not connected" phrase).
    """

    def test_refresh_failure_drops_credentials_and_returns_none(self):
        from google.auth.exceptions import RefreshError

        from integrations.google.auth import GoogleAuthManager

        manager = GoogleAuthManager()
        dead = MagicMock(expired=True, refresh_token="rt")
        dead.refresh.side_effect = RefreshError("invalid_grant: Token has been expired or revoked.")
        manager.gmail_credentials["u1"] = dead

        with (
            patch("integrations.google.auth.credentials_store.resolve_user_id", return_value="u1"),
            patch("integrations.google.auth.credentials_store.coerce_user_id", return_value=None),
        ):
            assert manager.get_credentials("gmail", "u1") is None
        assert "u1" not in manager.gmail_credentials

    def test_draft_tool_reports_not_connected(self):
        from integrations.gmail.tools import gmail_create_draft

        with patch("integrations.gmail.tools.google_auth_manager.get_credentials", return_value=None):
            result = gmail_create_draft.invoke(
                {"to": "a@example.com", "subject": "s", "body": "b"}
            )
        assert "not connected" in result.lower()
