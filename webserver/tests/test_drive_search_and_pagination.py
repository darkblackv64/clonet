"""Regression tests for two Google Drive bugs found via live testing
against a real account:

1. drive_search_files / drive_list_folders interpolated raw user input
   into a single-quoted Drive query literal with no escaping. A search
   term or folder id containing an apostrophe (e.g. "John's Proposal")
   broke the query outright with a 400 "Invalid Value" -- confirmed live.
2. Same undercounting bug class as HubSpot/Salesforce/Notion:
   drive_list_files/drive_search_files/drive_list_folders labeled the
   returned page's length as `total_results`, with no real total and no
   truncation signal. Drive's `fields` partial-response parameter also
   silently omits `nextPageToken` unless explicitly requested -- confirmed
   live that the old `fields` string never surfaced it even when more
   results existed.
"""

import json
from unittest.mock import MagicMock
from unittest.mock import patch

from integrations.drive.tools import _escape_drive_query_literal
from integrations.drive.tools import drive_list_files
from integrations.drive.tools import drive_list_folders
from integrations.drive.tools import drive_search_files


class TestEscapeDriveQueryLiteral:
    def test_escapes_a_single_apostrophe(self):
        assert _escape_drive_query_literal("John's Proposal") == "John\\'s Proposal"

    def test_escapes_backslashes_before_quotes(self):
        assert _escape_drive_query_literal("a\\b'c") == "a\\\\b\\'c"

    def test_leaves_plain_text_unchanged(self):
        assert _escape_drive_query_literal("Q3 Report") == "Q3 Report"


class TestSearchFilesEscapesApostrophes:
    def test_apostrophe_in_search_term_is_escaped_in_the_query(self):
        service = MagicMock()
        service.files.return_value.list.return_value.execute.return_value = {'files': []}
        with patch("integrations.drive.tools.get_drive_service", return_value=service):
            drive_search_files.func(search_term="John's Proposal", user_id="u1")
        _, kwargs = service.files.return_value.list.call_args
        assert "John\\'s Proposal" in kwargs['q']
        assert "John's Proposal" not in kwargs['q']


class TestListFoldersEscapesApostrophes:
    def test_apostrophe_in_parent_folder_id_is_escaped(self):
        service = MagicMock()
        service.files.return_value.list.return_value.execute.return_value = {'files': []}
        with patch("integrations.drive.tools.get_drive_service", return_value=service):
            drive_list_folders.func(parent_folder_id="abc'123", user_id="u1")
        _, kwargs = service.files.return_value.list.call_args
        assert "abc\\'123" in kwargs['q']


class TestTruncationReporting:
    def test_list_files_reports_truncated_when_next_page_token_present(self):
        service = MagicMock()
        service.files.return_value.list.return_value.execute.return_value = {
            'files': [{'id': 'f1', 'name': 'a'}],
            'nextPageToken': 'abc',
        }
        with patch("integrations.drive.tools.get_drive_service", return_value=service):
            raw = drive_list_files.func(max_results=1, user_id="u1")
        parsed = json.loads(raw)
        assert parsed['returned_count'] == 1
        assert parsed['truncated'] is True
        assert 'total_results' not in parsed

    def test_list_files_not_truncated_when_no_next_page_token(self):
        service = MagicMock()
        service.files.return_value.list.return_value.execute.return_value = {
            'files': [{'id': 'f1', 'name': 'a'}],
        }
        with patch("integrations.drive.tools.get_drive_service", return_value=service):
            raw = drive_list_files.func(user_id="u1")
        parsed = json.loads(raw)
        assert parsed['truncated'] is False

    def test_list_files_requests_next_page_token_in_fields(self):
        """The API silently omits nextPageToken unless it's in `fields`,
        even when more results exist -- confirmed live."""
        service = MagicMock()
        service.files.return_value.list.return_value.execute.return_value = {'files': []}
        with patch("integrations.drive.tools.get_drive_service", return_value=service):
            drive_list_files.func(user_id="u1")
        _, kwargs = service.files.return_value.list.call_args
        assert 'nextPageToken' in kwargs['fields']

    def test_search_files_reports_truncated(self):
        service = MagicMock()
        service.files.return_value.list.return_value.execute.return_value = {
            'files': [{'id': 'f1', 'name': 'a'}],
            'nextPageToken': 'abc',
        }
        with patch("integrations.drive.tools.get_drive_service", return_value=service):
            raw = drive_search_files.func(search_term="report", user_id="u1")
        parsed = json.loads(raw)
        assert parsed['truncated'] is True

    def test_list_folders_reports_truncated(self):
        service = MagicMock()
        service.files.return_value.list.return_value.execute.return_value = {
            'files': [{'id': 'f1', 'name': 'a'}],
            'nextPageToken': 'abc',
        }
        with patch("integrations.drive.tools.get_drive_service", return_value=service):
            raw = drive_list_folders.func(user_id="u1")
        parsed = json.loads(raw)
        assert parsed['truncated'] is True
