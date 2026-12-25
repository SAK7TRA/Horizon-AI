import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

MANAGEMENT = Path(__file__).resolve().parents[2] / "deployment" / "cloudflare" / "management"
sys.path.insert(0, str(MANAGEMENT))
import horizon_ai_health as health
import horizon_ai_notify as notify

class HealthTests(unittest.TestCase):
    def test_url_validation(self):
        self.assertIsNotNone(health.URL_RE.fullmatch("https://abc-123.trycloudflare.com"))
        self.assertIsNone(health.URL_RE.fullmatch("http://abc.trycloudflare.com"))
        self.assertIsNone(health.URL_RE.fullmatch("https://evil.example"))

    @patch.object(health, "dns_query")
    def test_resolver_uses_second_resolver_after_first_unavailable(self, query):
        query.side_effect = [("unavailable", []), ("addresses", ["1.1.1.1"])]
        status, addresses = health.resolve_public("abc.trycloudflare.com")
        self.assertEqual(status, "addresses")
        self.assertEqual(addresses, ["1.1.1.1"])
        self.assertEqual(query.call_count, 2)

    @patch.object(health, "dns_query")
    def test_all_nxdomain_is_distinguished(self, query):
        query.return_value = ("nxdomain", [])
        self.assertEqual(health.resolve_public("abc.trycloudflare.com"), ("nxdomain", []))

    @patch.object(health, "check")
    def test_long_dns_outage_recovers_without_connector_restart(self, check):
        check.side_effect = [(False, "NXDOMAIN")] * 9 + [(True, "healthy")]
        sleeps = []
        clock = [0.0]
        def fake_sleep(seconds):
            sleeps.append(seconds)
            clock[0] += seconds
        with patch.object(health.time, "sleep", side_effect=fake_sleep), \
             patch.object(health.time, "monotonic", side_effect=lambda: clock[0]):
            self.assertTrue(health.verify("abc.trycloudflare.com", lambda: True,
                                          log=lambda x: None, delays=(1, 2, 4), steady=1))
        self.assertEqual(check.call_count, 10)
        self.assertAlmostEqual(sum(sleeps), 13.0)

    @patch.object(health, "check", return_value=(False, "NXDOMAIN"))
    def test_connector_exit_stops_verification(self, check):
        self.assertFalse(health.verify("abc.trycloudflare.com", lambda: False,
                                       log=lambda x: None))
        check.assert_not_called()

    @patch.object(health, "_curl", return_value=b"<html>OmniRoute</html>")
    def test_https_health_requires_expected_content(self, curl):
        self.assertTrue(health.https_healthy("abc.trycloudflare.com", ["1.1.1.1"]))
        self.assertEqual(curl.call_args.kwargs["resolve"], "abc.trycloudflare.com:443:1.1.1.1")

    @patch.object(health, "_curl", return_value=b"<html>other app</html>")
    def test_wrong_application_is_not_healthy(self, _curl):
        self.assertFalse(health.https_healthy("abc.trycloudflare.com", ["1.1.1.1"]))

class NotificationTests(unittest.TestCase):
    def test_recipient_deduplication_and_comments(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "recipients"
            p.write_text("# comment\nAdmin@example.com\nAdmin@example.com\nother@example.org\n")
            self.assertEqual(notify.read_recipients(p),
                             ["Admin@example.com", "other@example.org"])

    def test_invalid_recipient_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "recipients"
            p.write_text("not-an-email\n")
            with self.assertRaises(ValueError):
                notify.read_recipients(p)

    def test_state_key_is_case_insensitive_for_domain(self):
        self.assertEqual(notify.state_key("host", "a@EXAMPLE.com"),
                         notify.state_key("host", "a@example.com"))

    def test_state_write_is_atomic_and_private(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            p = d / "state.json"
            notify.save_state(p, "accepted", "ok")
            self.assertEqual(notify.load_status(p), "accepted")
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)

    def test_inflight_is_converted_to_uncertain_and_not_resent(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            recipient = "a@example.com"
            key = notify.state_key("abc.trycloudflare.com", recipient)
            state = d / f"{key}.json"
            notify.save_state(state, "in-flight", "process interrupted")
            with patch.object(notify, "submit_mail") as send:
                result = notify.deliver_round(d, "abc.trycloudflare.com", [recipient],
                    "sender@example.com", "/tmp/msmtprc", "horizon-ai", lambda: True)
            self.assertEqual(result, ["uncertain"])
            send.assert_not_called()

    def test_each_recipient_has_independent_state(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            recipients = ["a@example.com", "b@example.com"]
            outcomes = iter([("accepted", "ok"), ("retry", "temporary")])
            with patch.object(notify, "submit_mail", side_effect=lambda *a: next(outcomes)):
                result = notify.deliver_round(d, "abc.trycloudflare.com", recipients,
                    "sender@example.com", "/tmp/msmtprc", "horizon-ai", lambda: True)
            self.assertEqual(result, ["accepted", "retry"])
            self.assertEqual(notify.load_status(d / f"{notify.state_key('abc.trycloudflare.com', recipients[0])}.json"), "accepted")
            self.assertEqual(notify.load_status(d / f"{notify.state_key('abc.trycloudflare.com', recipients[1])}.json"), "retry")

    def test_accepted_recipient_not_resent_on_next_round(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            r = "a@example.com"
            key = notify.state_key("abc.trycloudflare.com", r)
            notify.save_state(d / f"{key}.json", "accepted", "SMTP relay accepted")
            with patch.object(notify, "submit_mail") as send:
                result = notify.deliver_round(d, "abc.trycloudflare.com", [r],
                    "sender@example.com", "/tmp/msmtprc", "horizon-ai", lambda: True)
            self.assertEqual(result, ["accepted"])
            send.assert_not_called()

    def test_connector_dead_prevents_submission(self):
        with tempfile.TemporaryDirectory() as td:
            with patch.object(notify, "submit_mail") as send:
                result = notify.deliver_round(Path(td), "abc.trycloudflare.com", ["a@example.com"],
                    "sender@example.com", "/tmp/msmtprc", "horizon-ai", lambda: False)
            self.assertEqual(result, ["stopped"])
            send.assert_not_called()

    @patch.object(notify.subprocess, "run")
    def test_smtp_success(self, run):
        run.return_value.returncode = 0
        status, _ = notify.submit_mail("a@example.com", "abc.trycloudflare.com",
                                      "sender@example.com", "/tmp/msmtprc", "horizon-ai")
        self.assertEqual(status, "accepted")

    @patch.object(notify.subprocess, "run")
    def test_smtp_temporary_rejection_retries(self, run):
        run.return_value.returncode = 1
        run.return_value.stdout = b"host=mail smtpstatus=450"
        status, _ = notify.submit_mail("a@example.com", "abc.trycloudflare.com",
                                      "sender@example.com", "/tmp/msmtprc", "horizon-ai")
        self.assertEqual(status, "retry")

    @patch.object(notify.subprocess, "run")
    def test_smtp_permanent_rejection_is_terminal(self, run):
        run.return_value.returncode = 1
        run.return_value.stdout = b"host=mail smtpstatus=550"
        status, _ = notify.submit_mail("a@example.com", "abc.trycloudflare.com",
                                      "sender@example.com", "/tmp/msmtprc", "horizon-ai")
        self.assertEqual(status, "permanent")

    @patch.object(notify.subprocess, "run", side_effect=__import__("subprocess").TimeoutExpired("msmtp", 25))
    def test_smtp_timeout_is_uncertain(self, _run):
        status, _ = notify.submit_mail("a@example.com", "abc.trycloudflare.com",
                                      "sender@example.com", "/tmp/msmtprc", "horizon-ai")
        self.assertEqual(status, "uncertain")

    def test_message_id_stable_per_host_and_recipient(self):
        # Stable key is the idempotency basis for a notification.
        self.assertEqual(notify.state_key("host", "x@example.com"),
                         notify.state_key("host", "x@example.com"))
        self.assertNotEqual(notify.state_key("host1", "x@example.com"),
                            notify.state_key("host2", "x@example.com"))

if __name__ == "__main__":
    unittest.main(verbosity=2)
