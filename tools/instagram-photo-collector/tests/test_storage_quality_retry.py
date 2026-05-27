from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
import responses


def _dt(day: int) -> datetime:
    return datetime(2026, 5, day, 12, 30, 5, tzinfo=timezone.utc)


def test_f_01_filename_matches_expected_pattern() -> None:
    from instagram_photo_collector.storage import build_filename

    filename = build_filename(_dt(1), "C1aBcDeFgHi", 0, ".jpg")

    assert filename == "20260501T123005Z_C1aBcDeFgHi_00.jpg"


def test_f_02_lexical_sort_matches_time_sort() -> None:
    from instagram_photo_collector.storage import build_filename

    names = [
        build_filename(_dt(3), "C", 0, ".jpg"),
        build_filename(_dt(1), "A", 0, ".jpg"),
        build_filename(_dt(2), "B", 0, ".jpg"),
    ]

    assert sorted(names) == [
        "20260501T123005Z_A_00.jpg",
        "20260502T123005Z_B_00.jpg",
        "20260503T123005Z_C_00.jpg",
    ]


def test_f_03_existing_file_is_skipped_without_overwrite(tmp_path: Path) -> None:
    from instagram_photo_collector.models import DownloadCandidate
    from instagram_photo_collector.storage import save_content

    candidate = DownloadCandidate(_dt(1), "same", 0, "https://image")
    path = tmp_path / "20260501T123005Z_same_00.jpg"
    path.write_bytes(b"original")

    result = save_content(tmp_path, candidate, b"new", ".jpg")

    assert result.status == "skipped"
    assert path.read_bytes() == b"original"


def test_f_04_disk_write_failure_raises_storage_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import instagram_photo_collector.storage as storage
    from instagram_photo_collector.models import DownloadCandidate

    def fail_write(*args, **kwargs):
        raise OSError("No space left on device")

    monkeypatch.setattr(storage, "_write_atomic", fail_write)
    candidate = DownloadCandidate(_dt(1), "full", 0, "https://image")

    with pytest.raises(storage.StorageError, match="No space"):
        storage.save_content(tmp_path, candidate, b"content", ".jpg")


def test_f_05_same_shortcode_and_index_is_idempotent(tmp_path: Path) -> None:
    from instagram_photo_collector.models import DownloadCandidate
    from instagram_photo_collector.storage import save_content

    candidate = DownloadCandidate(_dt(1), "same", 0, "https://image")

    first = save_content(tmp_path, candidate, b"first", ".jpg")
    second = save_content(tmp_path, candidate, b"second", ".jpg")

    assert first.status == "saved"
    assert second.status == "skipped"
    assert first.path.read_bytes() == b"first"


@pytest.mark.parametrize(
    ("content_type", "url", "expected"),
    [
        ("image/jpeg", "https://cdn/no-extension", ".jpg"),
        ("image/heic", "https://cdn/no-extension", ".heic"),
        ("", "https://cdn/photo.png?x=1", ".png"),
        ("", "https://cdn/photo", ".jpg"),
    ],
)
def test_f_06_extension_uses_content_type_before_url(
    content_type: str,
    url: str,
    expected: str,
) -> None:
    from instagram_photo_collector.storage import choose_extension

    assert choose_extension(content_type, url) == expected


@responses.activate
def test_f_07_cdn_image_download_saves_non_empty_file(tmp_path: Path) -> None:
    from instagram_photo_collector.models import DownloadCandidate
    from instagram_photo_collector.storage import download_candidate

    responses.add(
        responses.GET,
        "https://cdn.example/photo",
        body=b"image-bytes",
        content_type="image/jpeg",
    )
    candidate = DownloadCandidate(_dt(1), "download", 0, "https://cdn.example/photo")

    result = download_candidate(tmp_path, candidate)

    assert result.status == "saved"
    assert result.path.read_bytes() == b"image-bytes"


def test_g_01_original_selects_largest_area_url() -> None:
    from instagram_photo_collector.models import MediaVersion
    from instagram_photo_collector.quality import select_url

    versions = [
        MediaVersion("https://small", 100, 100),
        MediaVersion("https://large", 200, 200),
    ]

    assert select_url(versions, "original") == "https://large"


def test_g_02_low_selects_smallest_area_url() -> None:
    from instagram_photo_collector.models import MediaVersion
    from instagram_photo_collector.quality import select_url

    versions = [
        MediaVersion("https://large", 200, 200),
        MediaVersion("https://small", 100, 100),
    ]

    assert select_url(versions, "low") == "https://small"


def test_g_03_single_version_is_used_for_original_and_low() -> None:
    from instagram_photo_collector.models import MediaVersion
    from instagram_photo_collector.quality import select_url

    versions = [MediaVersion("https://only", 100, 100)]

    assert select_url(versions, "original") == "https://only"
    assert select_url(versions, "low") == "https://only"


def test_h_01_network_error_retries_once_then_succeeds() -> None:
    from instagram_photo_collector.errors import NetworkError
    from instagram_photo_collector.retry import retry_network

    sleeps: list[int] = []
    calls = 0

    def operation() -> str:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise NetworkError("temporary")
        return "ok"

    assert retry_network(operation, sleep=sleeps.append) == "ok"
    assert sleeps == [1]


def test_h_02_network_error_stops_after_three_attempts() -> None:
    from instagram_photo_collector.errors import NetworkError
    from instagram_photo_collector.retry import retry_network

    sleeps: list[int] = []

    def operation() -> str:
        raise NetworkError("down")

    with pytest.raises(NetworkError):
        retry_network(operation, sleep=sleeps.append)

    assert sleeps == [1, 2]


def test_h_03_rate_limit_is_not_retried() -> None:
    from instagram_photo_collector.errors import RateLimitError
    from instagram_photo_collector.retry import retry_network

    sleeps: list[int] = []

    def operation() -> str:
        raise RateLimitError("please wait")

    with pytest.raises(RateLimitError):
        retry_network(operation, sleep=sleeps.append)

    assert sleeps == []


def test_h_04_partial_failure_preserves_successes_and_errors() -> None:
    from instagram_photo_collector.errors import PartialFailureError
    from instagram_photo_collector.models import DownloadCandidate
    from instagram_photo_collector.orchestrator import download_all

    candidates = [
        DownloadCandidate(_dt(1), "ok", 0, "https://ok"),
        DownloadCandidate(_dt(1), "bad", 0, "https://bad"),
    ]

    def downloader(candidate: DownloadCandidate):
        if candidate.code == "bad":
            raise OSError("failed")
        return "saved"

    with pytest.raises(PartialFailureError) as exc_info:
        download_all(candidates, downloader)

    assert exc_info.value.saved_count == 1
    assert exc_info.value.failed_count == 1


def test_h_05_successful_fallback_does_not_leak_traceback(capsys: pytest.CaptureFixture) -> None:
    import sys

    from instagram_photo_collector.retry import suppress_successful_stderr

    def operation() -> str:
        print("Traceback (most recent call last):", file=sys.stderr)
        return "ok"

    assert suppress_successful_stderr(operation) == "ok"
    assert "Traceback" not in capsys.readouterr().err

