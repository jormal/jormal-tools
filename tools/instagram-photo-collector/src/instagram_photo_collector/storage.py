from __future__ import annotations

import mimetypes
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import requests

from instagram_photo_collector.models import DownloadCandidate, SaveResult


class StorageError(RuntimeError):
    pass


def build_filename(taken_at: datetime, shortcode: str, index: int, ext: str) -> str:
    normalized_ext = ext if ext.startswith(".") else f".{ext}"
    timestamp = taken_at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"{timestamp}_{shortcode}_{index:02d}{normalized_ext}"


def choose_extension(content_type: str | None, url: str) -> str:
    media_type = (content_type or "").split(";", 1)[0].strip().lower()
    if media_type == "image/jpeg":
        return ".jpg"
    if media_type == "image/heic":
        return ".heic"
    if media_type:
        guessed = mimetypes.guess_extension(media_type)
        if guessed:
            return ".jpg" if guessed in {".jpe", ".jpeg"} else guessed

    suffix = Path(urlparse(url).path).suffix
    return suffix or ".jpg"


def _write_atomic(path: Path, content: bytes) -> None:
    temp_path = path.with_name(f".{path.name}.tmp")
    try:
        temp_path.write_bytes(content)
        temp_path.replace(path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def save_content(
    out_dir: Path,
    candidate: DownloadCandidate,
    content: bytes,
    ext: str,
) -> SaveResult:
    path = out_dir / build_filename(
        candidate.taken_at, candidate.code, candidate.index, ext
    )
    if path.exists():
        return SaveResult("skipped", path)
    try:
        _write_atomic(path, content)
    except OSError as exc:
        raise StorageError(str(exc)) from exc
    return SaveResult("saved", path)


def _response_content(chunks: Iterable[bytes]) -> bytes:
    return b"".join(chunk for chunk in chunks if chunk)


def download_candidate(out_dir: Path, candidate: DownloadCandidate) -> SaveResult:
    response = requests.get(candidate.url, timeout=30)
    if not 200 <= response.status_code < 300:
        raise StorageError(f"download failed with HTTP {response.status_code}")
    content = _response_content(response.iter_content(chunk_size=64 * 1024))
    if not content:
        raise StorageError("downloaded file is empty")
    ext = choose_extension(response.headers.get("Content-Type"), candidate.url)
    return save_content(out_dir, candidate, content, ext)
