from __future__ import annotations

from collections.abc import Sequence

from instagram_photo_collector.models import MediaVersion


class QualityError(ValueError):
    pass


def _area(version: MediaVersion) -> int:
    return version.width * version.height


def select_url(versions: Sequence[MediaVersion], quality: str) -> str:
    if not versions:
        raise QualityError("no media versions available")
    if quality == "original":
        return max(versions, key=_area).url
    if quality == "low":
        return min(versions, key=_area).url
    raise QualityError(f"unsupported quality: {quality}")
