"""Retry state for the Horizon AI notification worker."""
from dataclasses import dataclass
from typing import Optional


@dataclass
class NotifierRetry:
    backoff: int = 5
    retry_at: Optional[float] = None
    finished: bool = False

    def initial_failure(self, now: float) -> None:
        self.retry_at = now + self.backoff
        self.backoff = min(self.backoff * 2, 300)

    def worker_exited(self, returncode: int, now: float) -> None:
        if returncode == 0:
            self.finished = True
            self.retry_at = None
            return

        self.retry_at = now + self.backoff
        self.backoff = min(self.backoff * 2, 300)

    def restart_failed(self, now: float) -> None:
        self.retry_at = now + self.backoff
        self.backoff = min(self.backoff * 2, 300)

    def restart_succeeded(self) -> None:
        self.retry_at = None

    def due(self, now: float) -> bool:
        return (
            not self.finished
            and self.retry_at is not None
            and now >= self.retry_at
        )
