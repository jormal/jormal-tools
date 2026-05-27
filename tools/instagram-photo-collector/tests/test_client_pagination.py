from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest


def _dt(day: int) -> datetime:
    return datetime(2026, 5, day, tzinfo=UTC)


def _media(
    day: int,
    code: str,
    media_type: int,
    *,
    resources: list | None = None,
    thumbnail_url: str | None = None,
    unavailable: bool = False,
):
    return SimpleNamespace(
        code=code,
        taken_at=_dt(day),
        media_type=media_type,
        thumbnail_url=thumbnail_url,
        resources=resources or [],
        unavailable=unavailable,
    )


def _resource(media_type: int, url: str | None = None):
    return SimpleNamespace(media_type=media_type, thumbnail_url=url)


class _LookupClient:
    def __init__(self, result=None, error: Exception | None = None) -> None:
        self.result = result
        self.error = error

    def user_id_from_username(self, username: str):
        if self.error is not None:
            raise self.error
        return "123"

    def user_info(self, user_id: str):
        return self.result


def test_c_01_missing_account_fails() -> None:
    from instagram_photo_collector.client import (
        AccountLookupError,
        InstagramClientAdapter,
    )

    client = _LookupClient(error=LookupError("missing"))

    with pytest.raises(AccountLookupError, match="not found"):
        InstagramClientAdapter(client).lookup_user("missing")


def test_c_02_private_unfollowed_account_fails() -> None:
    from instagram_photo_collector.client import (
        AccountLookupError,
        InstagramClientAdapter,
    )

    result = SimpleNamespace(
        pk="123",
        username="private",
        is_private=True,
        following=False,
    )

    with pytest.raises(AccountLookupError, match="access"):
        InstagramClientAdapter(_LookupClient(result=result)).lookup_user("private")


def test_c_03_private_followed_account_succeeds() -> None:
    from instagram_photo_collector.client import InstagramClientAdapter

    result = SimpleNamespace(
        pk="123",
        username="private",
        is_private=True,
        following=True,
    )

    adapter = InstagramClientAdapter(_LookupClient(result=result))
    profile = adapter.lookup_user("private")

    assert profile.user_id == "123"
    assert profile.username == "private"


def test_c_04_public_account_succeeds() -> None:
    from instagram_photo_collector.client import InstagramClientAdapter

    result = SimpleNamespace(pk="123", username="public", is_private=False)

    profile = InstagramClientAdapter(_LookupClient(result=result)).lookup_user("public")

    assert profile.user_id == "123"
    assert profile.username == "public"


class _PageClient:
    def __init__(self, pages: list[list]) -> None:
        self.pages = pages
        self.calls: list[str] = []

    def user_medias_paginated(
        self,
        user_id: str,
        amount: int = 33,
        end_cursor: str = "",
    ):
        self.calls.append(end_cursor)
        index = int(end_cursor or "0")
        next_index = index + 1
        next_cursor = str(next_index) if next_index < len(self.pages) else ""
        return self.pages[index], next_cursor

    def media_info(self, media_pk: str):
        raise AssertionError("media_info should not be called")


def test_d_01_no_posts_in_range_returns_empty_scan() -> None:
    from instagram_photo_collector.pagination import scan_media

    client = _PageClient([[_media(1, "old", 1, thumbnail_url="https://old")]])

    result = scan_media(client, "123", _dt(10), _dt(20), "original")

    assert result.posts_in_range == 0
    assert result.candidates == []


def test_d_02_one_post_in_range_is_collected() -> None:
    from instagram_photo_collector.pagination import scan_media

    client = _PageClient([[_media(12, "one", 1, thumbnail_url="https://one")]])

    result = scan_media(client, "123", _dt(10), _dt(20), "original")

    assert result.posts_in_range == 1
    assert [candidate.code for candidate in result.candidates] == ["one"]


def test_d_03_pagination_boundary_collects_all_without_duplicates() -> None:
    from instagram_photo_collector.pagination import scan_media

    client = _PageClient(
        [
            [_media(20, "new", 1, thumbnail_url="https://new")],
            [_media(19, "next", 1, thumbnail_url="https://next")],
        ],
    )

    result = scan_media(client, "123", _dt(10), _dt(20), "original")

    assert [candidate.code for candidate in result.candidates] == ["new", "next"]
    assert client.calls == ["", "1"]


def test_d_04_from_boundary_is_included() -> None:
    from instagram_photo_collector.pagination import scan_media

    client = _PageClient([[_media(10, "from", 1, thumbnail_url="https://from")]])

    result = scan_media(client, "123", _dt(10), _dt(20), "original")

    assert [candidate.code for candidate in result.candidates] == ["from"]


def test_d_05_to_boundary_is_included() -> None:
    from instagram_photo_collector.pagination import scan_media

    client = _PageClient([[_media(20, "to", 1, thumbnail_url="https://to")]])

    result = scan_media(client, "123", _dt(10), _dt(20), "original")

    assert [candidate.code for candidate in result.candidates] == ["to"]


def test_d_06_page_with_older_post_stops_before_next_api_call() -> None:
    from instagram_photo_collector.pagination import scan_media

    client = _PageClient(
        [
            [
                _media(10, "boundary", 1, thumbnail_url="https://boundary"),
                _media(9, "old", 1, thumbnail_url="https://old"),
            ],
            [_media(8, "older", 1, thumbnail_url="https://older")],
        ],
    )

    result = scan_media(client, "123", _dt(10), _dt(20), "original")

    assert [candidate.code for candidate in result.candidates] == ["boundary"]
    assert client.calls == [""]


def test_e_01_single_photo_creates_index_zero_candidate() -> None:
    from instagram_photo_collector.pagination import scan_media

    client = _PageClient([[_media(12, "photo", 1, thumbnail_url="https://photo")]])

    result = scan_media(client, "123", _dt(10), _dt(20), "original")

    assert result.candidates[0].index == 0


def test_e_02_carousel_photo_indexes_follow_original_order() -> None:
    from instagram_photo_collector.pagination import scan_media

    post = _media(
        12,
        "carousel",
        8,
        resources=[_resource(1, "https://0"), _resource(1, "https://1")],
    )
    client = _PageClient([[post]])

    result = scan_media(client, "123", _dt(10), _dt(20), "original")

    assert [candidate.index for candidate in result.candidates] == [0, 1]


def test_e_03_video_post_is_skipped_and_counted() -> None:
    from instagram_photo_collector.pagination import scan_media

    client = _PageClient([[_media(12, "video", 2)]])

    result = scan_media(client, "123", _dt(10), _dt(20), "original")

    assert result.candidates == []
    assert result.skipped_videos == 1


def test_e_04_mixed_carousel_saves_photos_and_counts_video() -> None:
    from instagram_photo_collector.pagination import scan_media

    post = _media(
        12,
        "mixed",
        8,
        resources=[
            _resource(2, "https://video"),
            _resource(1, "https://photo"),
        ],
    )

    result = scan_media(_PageClient([[post]]), "123", _dt(10), _dt(20), "original")

    assert [(candidate.code, candidate.index) for candidate in result.candidates] == [
        ("mixed", 1),
    ]
    assert result.skipped_videos == 1


def test_e_05_unavailable_post_warns_and_continues() -> None:
    from instagram_photo_collector.pagination import scan_media

    client = _PageClient(
        [
            [
                _media(12, "gone", 1, thumbnail_url="https://gone", unavailable=True),
                _media(12, "ok", 1, thumbnail_url="https://ok"),
            ],
        ],
    )

    result = scan_media(client, "123", _dt(10), _dt(20), "original")

    assert [candidate.code for candidate in result.candidates] == ["ok"]
    assert result.warnings == ["post gone is unavailable"]


def test_e_06_carousel_uses_resources_without_media_info() -> None:
    from instagram_photo_collector.pagination import scan_media

    post = _media(12, "carousel", 8, resources=[_resource(1, "https://photo")])
    client = _PageClient([[post]])

    result = scan_media(client, "123", _dt(10), _dt(20), "original")

    assert result.candidates[0].url == "https://photo"


def test_h_06_media_info_failure_does_not_block_required_path() -> None:
    from instagram_photo_collector.pagination import scan_media

    post = _media(12, "carousel", 8, resources=[_resource(1, "https://photo")])
    client = _PageClient([[post]])

    result = scan_media(client, "123", _dt(10), _dt(20), "original")

    assert [candidate.url for candidate in result.candidates] == ["https://photo"]
