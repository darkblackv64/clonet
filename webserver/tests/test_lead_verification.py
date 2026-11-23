"""Tests for services.lead_verification — email validation."""

from unittest.mock import AsyncMock
from unittest.mock import patch

import dns.exception
import dns.resolver

from services import lead_verification
from services.lead_verification import _verify_free
from services.lead_verification import verify_email


class TestVerifyFree:
    def test_invalid_syntax_rejected_without_dns_lookup(self):
        result = _verify_free("not-an-email")
        assert result["valid"] is False
        assert result["reason"] == "invalid_syntax"
        assert result["provider"] == "free"

    def test_disposable_domain_rejected(self):
        result = _verify_free("someone@mailinator.com")
        assert result["valid"] is False
        assert result["reason"] == "disposable_domain"

    def test_disposable_domain_check_is_case_insensitive(self):
        result = _verify_free("someone@MAILINATOR.COM")
        assert result["valid"] is False
        assert result["reason"] == "disposable_domain"

    @patch("services.lead_verification._domain_resolves", return_value=False)
    def test_domain_that_does_not_resolve_is_rejected(self, _mock_resolve):
        result = _verify_free("someone@this-domain-does-not-exist.invalid")
        assert result["valid"] is False
        assert result["reason"] == "domain_does_not_resolve"

    @patch("services.lead_verification._domain_resolves", return_value=True)
    def test_passes_when_syntax_ok_not_disposable_and_resolves(self, _mock_resolve):
        result = _verify_free("maria@acme.com")
        assert result["valid"] is True
        assert result["reason"] == "passed_free_checks"


class TestVerifyEmail:
    async def test_uses_zerobounce_when_api_key_configured(self):
        fake_zerobounce = AsyncMock(return_value={"valid": True, "reason": "valid", "provider": "zerobounce"})
        with (
            patch("services.lead_verification.os.getenv", return_value="fake-key"),
            patch("services.lead_verification._verify_zerobounce", fake_zerobounce),
        ):
            result = await verify_email("maria@acme.com")
        assert result["provider"] == "zerobounce"
        fake_zerobounce.assert_awaited_once_with("maria@acme.com", "fake-key")

    async def test_falls_back_to_free_check_when_zerobounce_fails(self):
        with (
            patch("services.lead_verification.os.getenv", return_value="fake-key"),
            patch(
                "services.lead_verification._verify_zerobounce",
                AsyncMock(side_effect=RuntimeError("API down")),
            ),
            patch("services.lead_verification._domain_resolves", return_value=True),
        ):
            result = await verify_email("maria@acme.com")
        assert result["provider"] == "free"
        assert result["valid"] is True

    async def test_uses_free_check_when_no_api_key(self):
        with (
            patch("services.lead_verification.os.getenv", return_value=None),
            patch("services.lead_verification._domain_resolves", return_value=True),
        ):
            result = await verify_email("maria@acme.com")
        assert result["provider"] == "free"


class TestDomainResolves:
    """The real DNS rules, with the resolver faked (no network)."""

    @staticmethod
    def _mx(*hosts):
        return [type("R", (), {"exchange": h})() for h in hosts]

    def _resolver(self, answers):
        """answers: {record_type: list | Exception}"""

        def resolve(domain, record_type, lifetime=None):
            result = answers.get(record_type, dns.resolver.NoAnswer())
            if isinstance(result, Exception):
                raise result
            return result

        return patch("services.lead_verification.dns.resolver.resolve", side_effect=resolve)

    def test_domain_with_mx_but_no_website_passes(self):
        with self._resolver({"MX": self._mx("mail.example.com.")}):
            assert lead_verification._domain_resolves("example.com") is True

    def test_no_mx_but_a_record_passes_by_implicit_mx_rule(self):
        with self._resolver({"A": ["1.2.3.4"]}):
            assert lead_verification._domain_resolves("example.com") is True

    def test_no_mx_and_no_address_fails(self):
        with self._resolver({}):
            assert lead_verification._domain_resolves("example.com") is False

    def test_null_mx_means_no_mail(self):
        with self._resolver({"MX": self._mx("."), "A": ["1.2.3.4"]}):
            assert lead_verification._domain_resolves("example.com") is False

    def test_nonexistent_domain_fails(self):
        with self._resolver({"MX": dns.resolver.NXDOMAIN()}):
            assert lead_verification._domain_resolves("nope.invalid") is False

    def test_dns_timeout_is_not_treated_as_a_bad_address(self):
        with self._resolver({"MX": dns.exception.Timeout()}):
            assert lead_verification._domain_resolves("example.com") is True
