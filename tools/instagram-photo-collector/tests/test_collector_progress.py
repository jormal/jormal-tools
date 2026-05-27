from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest


def _dt(day: int) -> datetime:
    return datetime(2026, 1, day, tzinfo=UTC)


def _request(out_dir: Path):
    from instagram_photo_collector.models import CollectionRequest

    return CollectionRequest(
        account="jormal",
        from_time=_dt(1),
        to_time=_dt(20),
        out_dir=out_dir,
        quality="original",
    )


def _candidate(index: int):
    from instagram_photo_collector.models import DownloadCandidate

    return DownloadCandidate(
        taken_at=_dt(index),
        code=f"code{index}",
        index=0,
        url=f"https://cdn.example/{index}.jpg",
    )


def _patch_collector_dependencies(
    monkeypatch: pytest.MonkeyPatch,
    candidates: list[object],
) -> None:
    import instagram_photo_collector.collector as collector_module
    from instagram_photo_collector.models import SaveResult, ScanResult, UserProfile

    class FakeAdapter:
        def __init__(self, client: object) -> None:
            self.client = client

        def lookup_user(self, account: str) -> UserProfile:
            return UserProfile(user_id="123", username=account)

    def scan_media(*args, logger=None, **kwargs) -> ScanResult:
        if logger is not None:
            logger(
                "scanned page 1: "
                f"{len(candidates)} posts, {len(candidates)} in range, "
                f"{len(candidates)} photos queued",
            )
        return ScanResult(posts_in_range=len(candidates), candidates=candidates)

    def download_candidate(out_dir: Path, candidate) -> SaveResult:
        return SaveResult("saved", out_dir / f"{candidate.code}.jpg")

    monkeypatch.setattr(collector_module, "load_credentials", lambda path: object())
    monkeypatch.setattr(
        collector_module,
        "authenticate",
        lambda client, credentials, session_path: client,
    )
    monkeypatch.setattr(collector_module, "InstagramClientAdapter", FakeAdapter)
    monkeypatch.setattr(collector_module, "scan_media", scan_media)
    monkeypatch.setattr(
        collector_module,
        "_download_with_retry",
        download_candidate,
    )


def test_j_01_default_progress_logs_download_totals_sparsely(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from instagram_photo_collector.collector import InstagramPhotoCollector

    candidates = [_candidate(index) for index in range(1, 13)]
    _patch_collector_dependencies(monkeypatch, candidates)
    logs: list[str] = []

    collector = InstagramPhotoCollector(client=object(), logger=logs.append)
    summary = collector.run(_request(tmp_path))

    assert summary.saved_photos == 12
    assert "downloaded 10/12 photos (saved=10, skipped=0, failed=0)" in logs
    assert "downloaded 12/12 photos (saved=12, skipped=0, failed=0)" in logs
    assert not any("download 1/12 saved" in log for log in logs)


def test_j_02_verbose_progress_logs_each_download(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from instagram_photo_collector.collector import InstagramPhotoCollector

    candidates = [_candidate(index) for index in range(1, 4)]
    _patch_collector_dependencies(monkeypatch, candidates)
    logs: list[str] = []

    collector = InstagramPhotoCollector(
        client=object(),
        logger=logs.append,
        verbose=True,
    )
    summary = collector.run(_request(tmp_path))

    assert summary.saved_photos == 3
    assert "download 1/3 saved: code1.jpg" in logs
    assert "download 2/3 saved: code2.jpg" in logs
    assert "download 3/3 saved: code3.jpg" in logs
    assert "downloaded 3/3 photos (saved=3, skipped=0, failed=0)" in logs
