from __future__ import annotations

import contextlib
import io
import sys
from collections.abc import Callable

from instagram_photo_collector.errors import NetworkError, RateLimitError


def retry_network[T](
    operation: Callable[[], T],
    *,
    sleep: Callable[[int], object],
) -> T:
    delays = [1, 2]
    for attempt in range(3):
        try:
            return operation()
        except RateLimitError:
            raise
        except NetworkError:
            if attempt == len(delays):
                raise
            sleep(delays[attempt])
    raise RuntimeError("unreachable retry state")


def suppress_successful_stderr[T](operation: Callable[[], T]) -> T:
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stderr(buffer):
            return operation()
    except Exception:
        leaked = buffer.getvalue()
        if leaked:
            sys.stderr.write(leaked)
        raise
