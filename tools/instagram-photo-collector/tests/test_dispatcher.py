from __future__ import annotations

import subprocess

from conftest import REPO_ROOT


def test_i_01_dispatcher_lists_instagram_photo_collector() -> None:
    result = subprocess.run(
        ["./tools.py"],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "instagram-photo-collector" in result.stdout

