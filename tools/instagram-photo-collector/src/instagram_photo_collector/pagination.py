from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from instagram_photo_collector.models import (
    DownloadCandidate,
    MediaVersion,
    ScanResult,
)
from instagram_photo_collector.quality import select_url

PHOTO = 1
VIDEO = 2
CAROUSEL = 8


def _attr(obj: object, name: str, default: object = None) -> object:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _media_type(obj: object) -> int | None:
    value = _attr(obj, "media_type")
    return int(value) if value is not None else None


def _code(media: object) -> str:
    return str(_attr(media, "code", "") or _attr(media, "shortcode", ""))


def _taken_at(media: object) -> datetime:
    value = _attr(media, "taken_at")
    if not isinstance(value, datetime):
        raise ValueError("media is missing taken_at datetime")
    return value


def _is_unavailable(media: object) -> bool:
    return bool(_attr(media, "unavailable", False))


def _versions_from_media(media: object) -> list[MediaVersion]:
    image_versions = _attr(media, "image_versions2", None)
    candidates = _attr(image_versions, "candidates", None)
    if isinstance(image_versions, dict):
        candidates = image_versions.get("candidates")
    versions: list[MediaVersion] = []
    for candidate in candidates or []:
        url = _attr(candidate, "url")
        width = _attr(candidate, "width", 0)
        height = _attr(candidate, "height", 0)
        if url:
            versions.append(MediaVersion(str(url), int(width or 0), int(height or 0)))
    thumbnail_url = _attr(media, "thumbnail_url")
    if thumbnail_url and not versions:
        versions.append(MediaVersion(str(thumbnail_url), 0, 0))
    return versions


def _photo_candidate(
    media: object,
    *,
    taken_at: datetime,
    code: str,
    index: int,
    quality: str,
) -> DownloadCandidate | None:
    versions = _versions_from_media(media)
    if not versions:
        return None
    return DownloadCandidate(
        taken_at=taken_at,
        code=code,
        index=index,
        url=select_url(versions, quality),
    )


def _extract_candidates(
    media: object,
    quality: str,
) -> tuple[list[DownloadCandidate], int]:
    media_type = _media_type(media)
    taken_at = _taken_at(media)
    code = _code(media)
    if media_type == PHOTO:
        candidate = _photo_candidate(
            media,
            taken_at=taken_at,
            code=code,
            index=0,
            quality=quality,
        )
        return ([candidate] if candidate else [], 0)
    if media_type == VIDEO:
        return ([], 1)
    if media_type == CAROUSEL:
        candidates: list[DownloadCandidate] = []
        skipped_videos = 0
        resources = _attr(media, "resources", []) or []
        for index, resource in enumerate(resources):
            resource_type = _media_type(resource)
            if resource_type == PHOTO:
                candidate = _photo_candidate(
                    resource,
                    taken_at=taken_at,
                    code=code,
                    index=index,
                    quality=quality,
                )
                if candidate is not None:
                    candidates.append(candidate)
            else:
                skipped_videos += 1
        return candidates, skipped_videos
    return ([], 0)


def scan_media(
    client: object,
    user_id: str,
    from_time: datetime,
    to_time: datetime,
    quality: str,
    *,
    page_size: int = 33,
    logger: Callable[[str], None] | None = None,
) -> ScanResult:
    end_cursor = ""
    candidates: list[DownloadCandidate] = []
    warnings: list[str] = []
    posts_in_range = 0
    skipped_videos = 0
    page_number = 0

    while True:
        page, next_cursor = client.user_medias_paginated(
            user_id,
            amount=page_size,
            end_cursor=end_cursor,
        )
        page_number += 1
        saw_older = False
        for media in page:
            taken_at = _taken_at(media)
            if taken_at < from_time:
                saw_older = True
                continue
            if taken_at > to_time:
                continue
            if _is_unavailable(media):
                warnings.append(f"post {_code(media)} is unavailable")
                continue
            posts_in_range += 1
            media_candidates, media_videos = _extract_candidates(media, quality)
            candidates.extend(media_candidates)
            skipped_videos += media_videos
        if logger is not None:
            logger(
                f"scanned page {page_number}: {len(page)} posts, "
                f"{posts_in_range} in range, {len(candidates)} photos queued",
            )
        if saw_older or not next_cursor:
            if logger is not None and saw_older:
                logger(
                    f"stopped after page {page_number}: "
                    "reached posts older than --from",
                )
            break
        end_cursor = next_cursor

    return ScanResult(
        posts_in_range=posts_in_range,
        candidates=candidates,
        skipped_videos=skipped_videos,
        warnings=warnings,
    )
