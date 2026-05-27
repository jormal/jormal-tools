from __future__ import annotations


class NetworkError(RuntimeError):
    pass


class RateLimitError(RuntimeError):
    pass


class PartialFailureError(RuntimeError):
    def __init__(self, saved_count: int, failed_count: int) -> None:
        super().__init__(
            f"partial failure: saved={saved_count} failed={failed_count}",
        )
        self.saved_count = saved_count
        self.failed_count = failed_count
