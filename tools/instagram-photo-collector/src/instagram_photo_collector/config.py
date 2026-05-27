from __future__ import annotations

import os
import stat
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from dotenv import dotenv_values


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Credentials:
    username: str
    password: str


def _warn_if_env_permissions_are_loose(env_path: Path, stderr: TextIO) -> None:
    mode = stat.S_IMODE(env_path.stat().st_mode)
    if mode & 0o077:
        print(
            f"warning: {env_path} permissions are {mode:o}; recommended 600",
            file=stderr,
        )


def load_credentials(
    env_path: Path,
    *,
    environ: Mapping[str, str] | None = None,
    stderr: TextIO | None = None,
) -> Credentials:
    environ = os.environ if environ is None else environ
    stderr = sys.stderr if stderr is None else stderr
    file_values: dict[str, str | None] = {}

    if env_path.exists():
        _warn_if_env_permissions_are_loose(env_path, stderr)
        file_values = dict(dotenv_values(env_path))

    username = environ.get("IG_USERNAME") or file_values.get("IG_USERNAME")
    password = environ.get("IG_PASSWORD") or file_values.get("IG_PASSWORD")
    missing = [
        key
        for key, value in (("IG_USERNAME", username), ("IG_PASSWORD", password))
        if not value
    ]
    if missing:
        location = env_path if env_path.exists() else f"{env_path} or shell environment"
        missing_text = ", ".join(missing)
        raise ConfigError(f"missing required credentials {missing_text} in {location}")
    return Credentials(str(username), str(password))
