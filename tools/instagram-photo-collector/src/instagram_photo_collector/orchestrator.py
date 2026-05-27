from __future__ import annotations

from collections.abc import Callable, Iterable

from instagram_photo_collector.errors import PartialFailureError
from instagram_photo_collector.models import DownloadCandidate


def download_all(
    candidates: Iterable[DownloadCandidate],
    downloader: Callable[[DownloadCandidate], object],
) -> list[object]:
    results: list[object] = []
    failed = 0
    for candidate in candidates:
        try:
            results.append(downloader(candidate))
        except Exception:
            failed += 1
    if failed:
        raise PartialFailureError(saved_count=len(results), failed_count=failed)
    return results
