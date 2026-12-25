import sys
import unittest
from pathlib import Path

MANAGEMENT = Path(__file__).resolve().parents[2] / "deployment" / "cloudflare" / "management"
sys.path.insert(0, str(MANAGEMENT))

from horizon_ai_retry import NotifierRetry


class NotifierRetryTests(unittest.TestCase):

    def test_initial_launch_failure_retries_after_five_seconds(self):
        retry = NotifierRetry()
        retry.initial_failure(100)

        self.assertFalse(retry.due(104.9))
        self.assertTrue(retry.due(105))

    def test_initial_failure_advances_backoff_for_next_failure(self):
        retry = NotifierRetry()
        retry.initial_failure(100)

        self.assertEqual(retry.retry_at, 105)
        self.assertEqual(retry.backoff, 10)

        retry.restart_failed(105)
        self.assertEqual(retry.retry_at, 115)
        self.assertEqual(retry.backoff, 20)

    def test_unexpected_exit_uses_exponential_backoff(self):
        retry = NotifierRetry()

        retry.worker_exited(1, 100)
        self.assertEqual(retry.retry_at, 105)
        self.assertEqual(retry.backoff, 10)

        retry.restart_succeeded()
        retry.worker_exited(1, 200)
        self.assertEqual(retry.retry_at, 210)
        self.assertEqual(retry.backoff, 20)

    def test_successful_exit_is_terminal(self):
        retry = NotifierRetry()
        retry.worker_exited(0, 100)

        self.assertTrue(retry.finished)
        self.assertIsNone(retry.retry_at)
        self.assertFalse(retry.due(10000))

    def test_restart_failure_increases_backoff(self):
        retry = NotifierRetry()
        retry.worker_exited(1, 100)

        # First retry is scheduled for 105; the next backoff is 10.
        retry.restart_failed(105)

        self.assertEqual(retry.retry_at, 115)
        self.assertEqual(retry.backoff, 20)
        self.assertFalse(retry.due(114))
        self.assertTrue(retry.due(115))

    def test_backoff_is_capped_at_300_seconds(self):
        retry = NotifierRetry(backoff=300)
        retry.worker_exited(1, 100)

        self.assertEqual(retry.retry_at, 400)
        self.assertEqual(retry.backoff, 300)


if __name__ == "__main__":
    unittest.main(verbosity=2)
