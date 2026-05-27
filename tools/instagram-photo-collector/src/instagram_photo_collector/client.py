from __future__ import annotations

from instagram_photo_collector.models import UserProfile


class AccountLookupError(RuntimeError):
    pass


def _attr(obj: object, name: str, default: object = None) -> object:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


class InstagramClientAdapter:
    def __init__(self, client: object) -> None:
        self._client = client

    def lookup_user(self, username: str) -> UserProfile:
        try:
            user_id = self._client.user_id_from_username(username)
            info = self._client.user_info(user_id)
        except Exception as exc:
            raise AccountLookupError(f"account not found: {username}") from exc

        is_private = bool(_attr(info, "is_private", False))
        following = bool(_attr(info, "following", False))
        if is_private and not following:
            raise AccountLookupError(f"access denied for private account: {username}")

        pk = str(_attr(info, "pk", user_id))
        resolved_username = str(_attr(info, "username", username))
        return UserProfile(user_id=pk, username=resolved_username)
