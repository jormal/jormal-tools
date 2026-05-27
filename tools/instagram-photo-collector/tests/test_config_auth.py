from __future__ import annotations

from dataclasses import dataclass
from io import StringIO
from pathlib import Path

import pytest


def test_b_01_missing_env_and_shell_values_fails(tmp_path: Path) -> None:
    from instagram_photo_collector.config import ConfigError, load_credentials

    with pytest.raises(ConfigError, match=r"IG_USERNAME.*IG_PASSWORD"):
        load_credentials(tmp_path / ".env", environ={})


def test_b_02_env_file_missing_required_keys_fails(tmp_path: Path) -> None:
    from instagram_photo_collector.config import ConfigError, load_credentials

    env_file = tmp_path / ".env"
    env_file.write_text("IG_USERNAME=\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="IG_PASSWORD"):
        load_credentials(env_file, environ={})


def test_b_03_world_readable_env_warns_but_continues(tmp_path: Path) -> None:
    from instagram_photo_collector.config import load_credentials

    env_file = tmp_path / ".env"
    env_file.write_text(
        "IG_USERNAME=file-user\nIG_PASSWORD=file-pass\n",
        encoding="utf-8",
    )
    env_file.chmod(0o644)
    stderr = StringIO()

    credentials = load_credentials(env_file, environ={}, stderr=stderr)

    assert credentials.username == "file-user"
    assert "permission" in stderr.getvalue().lower()


def test_b_04_shell_environment_overrides_env_file(tmp_path: Path) -> None:
    from instagram_photo_collector.config import load_credentials

    env_file = tmp_path / ".env"
    env_file.write_text(
        "IG_USERNAME=file-user\nIG_PASSWORD=file-pass\n",
        encoding="utf-8",
    )

    credentials = load_credentials(
        env_file,
        environ={"IG_USERNAME": "shell-user", "IG_PASSWORD": "shell-pass"},
    )

    assert credentials.username == "shell-user"
    assert credentials.password == "shell-pass"


class _SessionExpiredError(Exception):
    pass


class _TwoFactorRequiredError(Exception):
    pass


class _BadLoginError(Exception):
    pass


@dataclass
class _FakeClient:
    validate_error: Exception | None = None
    login_error: Exception | None = None

    def __post_init__(self) -> None:
        self.loaded: list[Path] = []
        self.login_calls: list[tuple[str, str]] = []
        self.dumped: list[Path] = []

    def load_settings(self, path: Path) -> None:
        self.loaded.append(path)

    def get_timeline_feed(self) -> None:
        if self.validate_error is not None:
            raise self.validate_error

    def login(self, username: str, password: str) -> None:
        self.login_calls.append((username, password))
        if self.login_error is not None:
            raise self.login_error

    def dump_settings(self, path: Path) -> None:
        self.dumped.append(path)
        path.write_text("{}", encoding="utf-8")


def test_b_05_cached_session_skips_relogin(tmp_path: Path) -> None:
    from instagram_photo_collector.auth import authenticate
    from instagram_photo_collector.config import Credentials

    session_path = tmp_path / "session.json"
    session_path.write_text("{}", encoding="utf-8")
    client = _FakeClient()

    authenticate(client, Credentials("user", "pass"), session_path)

    assert client.loaded == [session_path]
    assert client.login_calls == []


def test_b_06_expired_cached_session_relogs_and_saves(tmp_path: Path) -> None:
    from instagram_photo_collector.auth import authenticate
    from instagram_photo_collector.config import Credentials

    session_path = tmp_path / "session.json"
    session_path.write_text("{}", encoding="utf-8")
    client = _FakeClient(validate_error=_SessionExpiredError("expired"))

    authenticate(client, Credentials("user", "pass"), session_path)

    assert client.login_calls == [("user", "pass")]
    assert client.dumped == [session_path]
    assert session_path.stat().st_mode & 0o777 == 0o600


def test_b_07_login_failure_returns_auth_error(tmp_path: Path) -> None:
    from instagram_photo_collector.auth import AuthError, authenticate
    from instagram_photo_collector.config import Credentials

    client = _FakeClient(login_error=_BadLoginError("bad password"))

    with pytest.raises(AuthError, match="authentication failed"):
        authenticate(client, Credentials("user", "wrong"), tmp_path / "session.json")


def test_b_08_two_factor_challenge_is_explicit(tmp_path: Path) -> None:
    from instagram_photo_collector.auth import AuthError, authenticate
    from instagram_photo_collector.config import Credentials

    client = _FakeClient(login_error=_TwoFactorRequiredError("2fa"))

    with pytest.raises(AuthError, match="2FA"):
        authenticate(client, Credentials("user", "pass"), tmp_path / "session.json")
