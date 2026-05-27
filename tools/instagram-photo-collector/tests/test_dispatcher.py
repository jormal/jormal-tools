from __future__ import annotations

import subprocess
from pathlib import Path


def test_i_01_dispatcher_lists_instagram_photo_collector() -> None:
    repo_root = Path(__file__).resolve().parents[3]

    result = subprocess.run(
        ["./tools.py"],
        cwd=repo_root,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "instagram-photo-collector" in result.stdout
