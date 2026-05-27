from __future__ import annotations

from pathlib import Path

from instagram_photo_collector.config import Credentials


class AuthError(RuntimeError):
    pass


def _is_two_factor_error(exc: Exception) -> bool:
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    return "twofactor" in name or "two_factor" in name or "2fa" in text


def _session_is_valid(client: object) -> bool:
    validator = getattr(client, "get_timeline_feed", None)
    if validator is None:
        return True
    validator()
    return True


def _login(client: object, credentials: Credentials) -> None:
    try:
        client.login(credentials.username, credentials.password)
    except Exception as exc:
        if _is_two_factor_error(exc):
            raise AuthError("2FA is not supported") from exc
        raise AuthError(f"authentication failed: {exc}") from exc


def authenticate(
    client: object,
    credentials: Credentials,
    session_path: Path,
) -> object:
    if session_path.exists():
        try:
            client.load_settings(session_path)
            _session_is_valid(client)
            return client
        except Exception:
            pass

    _login(client, credentials)
    session_path.parent.mkdir(parents=True, exist_ok=True)
    client.dump_settings(session_path)
    session_path.chmod(0o600)
    return client
