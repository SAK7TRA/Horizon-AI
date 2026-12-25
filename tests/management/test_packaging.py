import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

class PackagingTests(unittest.TestCase):
    def test_management_installer_sources_exist(self):
        required = [
            "deployment/cloudflare/management/horizon_ai_health.py",
            "deployment/cloudflare/management/horizon_ai_notify.py",
            "deployment/cloudflare/management/horizon_ai_retry.py",
            "deployment/cloudflare/horizon-ai-management-tunnel",
            "deployment/scripts/horizon-ai-send-email",
            "deployment/systemd/horizon-ai-management-tunnel.service",
        ]
        for relative in required:
            with self.subTest(relative=relative):
                self.assertTrue((ROOT / relative).is_file())

    def test_webui_tunnel_dependencies_exist(self):
        required = [
            "deployment/cloudflare/webui/horizon_ai_webui_health.py",
            "deployment/cloudflare/webui/horizon_ai_webui_notify.py",
            "deployment/cloudflare/horizon-ai-webui-tunnel",
            "deployment/systemd/horizon-ai-webui-tunnel.service",
            "deployment/cloudflare/management/horizon_ai_retry.py",
        ]
        for relative in required:
            with self.subTest(relative=relative):
                self.assertTrue((ROOT / relative).is_file())

    def test_installer_references_repository_relative_sources(self):
        installer = (ROOT / "deployment/scripts/install.sh").read_text()
        self.assertIn('DEPLOYMENT_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"', installer)
        self.assertIn('cloudflare/management/horizon_ai_retry.py', installer)
        self.assertNotIn('$ROOT/bin/', installer)
        self.assertNotIn('$ROOT/systemd/', installer)

if __name__ == "__main__":
    unittest.main(verbosity=2)
