import sys
import unittest
from pathlib import Path
from unittest.mock import patch

WEBUI = Path(__file__).resolve().parents[2] / "deployment" / "cloudflare" / "webui"
MANAGEMENT = Path(__file__).resolve().parents[2] / "deployment" / "cloudflare" / "management"
sys.path.insert(0, str(MANAGEMENT))
sys.path.insert(0, str(WEBUI))
import horizon_ai_webui_health as health

class WebUIHealthTests(unittest.TestCase):
    @patch.object(health.subprocess, "run")
    def test_local_ready_accepts_nonempty_html(self, run):
        run.return_value.returncode = 0
        run.return_value.stdout = b"<html>Open WebUI</html>"
        self.assertTrue(health.local_ready("http://127.0.0.1:3001"))
        self.assertIn("=http,https", run.call_args.args[0])

    @patch.object(health.subprocess, "run")
    def test_local_ready_rejects_empty_response(self, run):
        run.return_value.returncode = 0
        run.return_value.stdout = b""
        self.assertFalse(health.local_ready("http://127.0.0.1:3001"))

    @patch.object(health, "resolve_public", return_value=("addresses", ["1.1.1.1"]))
    @patch.object(health, "https_healthy", return_value=True)
    def test_public_check_requires_dns_and_https(self, https, dns):
        self.assertEqual(health.check("abc.trycloudflare.com"),
                         (True, "public DNS and certificate-verified WebUI HTTPS passed"))
        https.assert_called_once_with("abc.trycloudflare.com", ["1.1.1.1"])

    @patch.object(health, "resolve_public", return_value=("nxdomain", []))
    def test_public_check_rejects_nxdomain(self, dns):
        ok, reason = health.check("abc.trycloudflare.com")
        self.assertFalse(ok)
        self.assertIn("nxdomain", reason)

if __name__ == "__main__":
    unittest.main(verbosity=2)
