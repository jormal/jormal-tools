from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True)
class CollectionRequest:
    account: str
    from_time: datetime
    to_time: datetime
    out_dir: Path
    quality: str


@dataclass(frozen=True)
class RunSummary:
    fetched_posts: int = 0
    saved_photos: int = 0
    skipped_photos: int = 0
    skipped_videos: int = 0
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class MediaVersion:
    url: str
    width: int
    height: int


@dataclass(frozen=True)
class DownloadCandidate:
    taken_at: datetime
    code: str
    index: int
    url: str


@dataclass(frozen=True)
class SaveResult:
    status: str
    path: Path


@dataclass(frozen=True)
class UserProfile:
    user_id: str
    username: str


@dataclass(frozen=True)
class ScanResult:
    posts_in_range: int = 0
    candidates: list[DownloadCandidate] = field(default_factory=list)
    skipped_videos: int = 0
    warnings: list[str] = field(default_factory=list)
