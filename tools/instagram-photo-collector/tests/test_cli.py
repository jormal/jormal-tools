from __future__ import annotations

from dataclasses import dataclass
from io import StringIO
from pathlib import Path

import pytest


@dataclass
class _Call:
    account: str
    quality: str


class _Collector:
    def __init__(self) -> None:
        self.calls: list[_Call] = []

    def run(self, request):
        from instagram_photo_collector.models import RunSummary

        self.calls.append(_Call(request.account, request.quality))
        return RunSummary(fetched_posts=1, saved_photos=1)


def _run_cli(argv: list[str], collector: _Collector | None = None):
    from instagram_photo_collector.cli import main

    stdout = StringIO()
    stderr = StringIO()
    selected = collector or _Collector()
    code = main(
        argv,
        collector_factory=lambda: selected,
        stdout=stdout,
        stderr=stderr,
    )
    return code, stdout.getvalue(), stderr.getvalue(), selected


def _valid_args(out_dir: Path) -> list[str]:
    return [
        "--account",
        "jormal",
        "--from",
        "2026-01-01T00:00:00Z",
        "--to",
        "2026-05-01T00:00:00Z",
        "--out",
        str(out_dir),
    ]


def test_a_01_all_required_arguments_succeed(tmp_path: Path) -> None:
    code, stdout, stderr, collector = _run_cli(_valid_args(tmp_path))

    assert code == 0
    assert stderr == ""
    assert "saved" in stdout
    assert collector.calls == [_Call("jormal", "original")]


@pytest.mark.parametrize(
    ("flag", "case_id"),
    [
        ("--account", "A-02"),
        ("--from", "A-03"),
        ("--to", "A-04"),
        ("--out", "A-05"),
    ],
)
def test_a_02_to_a_05_missing_required_arguments_fail(
    tmp_path: Path,
    flag: str,
    case_id: str,
) -> None:
    args = _valid_args(tmp_path)
    index = args.index(flag)
    del args[index : index + 2]

    code, _, stderr, _ = _run_cli(args)

    assert code != 0, case_id
    assert "required" in stderr.lower()


def test_a_06_from_after_to_fails(tmp_path: Path) -> None:
    args = _valid_args(tmp_path)
    args[args.index("--from") + 1] = "2026-05-01T00:00:00Z"
    args[args.index("--to") + 1] = "2026-01-01T00:00:00Z"

    code, _, stderr, _ = _run_cli(args)

    assert code != 0
    assert "from" in stderr.lower()
    assert "to" in stderr.lower()


def test_a_07_bad_iso8601_fails(tmp_path: Path) -> None:
    args = _valid_args(tmp_path)
    args[args.index("--from") + 1] = "not-a-date"

    code, _, stderr, _ = _run_cli(args)

    assert code != 0
    assert "iso 8601" in stderr.lower()


@pytest.mark.parametrize("flag", ["--from", "--to"])
def test_a_08_timezone_is_required(tmp_path: Path, flag: str) -> None:
    args = _valid_args(tmp_path)
    args[args.index(flag) + 1] = "2026-01-01T00:00:00"

    code, _, stderr, _ = _run_cli(args)

    assert code != 0
    assert "timezone" in stderr.lower()


def test_a_09_missing_output_directory_fails(tmp_path: Path) -> None:
    args = _valid_args(tmp_path / "missing")

    code, _, stderr, _ = _run_cli(args)

    assert code != 0
    assert "exist" in stderr.lower()


def test_a_10_output_path_must_be_directory(tmp_path: Path) -> None:
    file_path = tmp_path / "file"
    file_path.write_text("x", encoding="utf-8")

    code, _, stderr, _ = _run_cli(_valid_args(file_path))

    assert code != 0
    assert "directory" in stderr.lower()


def test_a_11_output_directory_must_be_writable(tmp_path: Path) -> None:
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    blocked.chmod(0o500)
    try:
        code, _, stderr, _ = _run_cli(_valid_args(blocked))
    finally:
        blocked.chmod(0o700)

    assert code != 0
    assert "writable" in stderr.lower()


def test_a_12_unsupported_quality_fails(tmp_path: Path) -> None:
    args = [*_valid_args(tmp_path), "--quality", "high"]

    code, _, stderr, _ = _run_cli(args)

    assert code != 0
    assert "invalid choice" in stderr.lower()


def test_a_13_default_quality_is_original(tmp_path: Path) -> None:
    code, _, _, collector = _run_cli(_valid_args(tmp_path))

    assert code == 0
    assert collector.calls[0].quality == "original"


def test_a_14_empty_account_fails(tmp_path: Path) -> None:
    args = _valid_args(tmp_path)
    args[args.index("--account") + 1] = ""

    code, _, stderr, _ = _run_cli(args)

    assert code != 0
    assert "account" in stderr.lower()


def test_a_15_verbose_flag_is_accepted(tmp_path: Path) -> None:
    code, _, _, collector = _run_cli([*_valid_args(tmp_path), "--verbose"])

    assert code == 0
    assert collector.calls == [_Call("jormal", "original")]


def test_a_16_default_collector_sends_progress_to_stderr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import instagram_photo_collector.cli as cli
    from instagram_photo_collector.models import RunSummary

    captured: dict[str, object] = {}

    class FakeInstagramPhotoCollector:
        def __init__(self, *, logger, verbose: bool) -> None:
            captured["logger"] = logger
            captured["verbose"] = verbose

        def run(self, request):
            captured["account"] = request.account
            captured["logger"]("fake progress")
            return RunSummary(fetched_posts=1, saved_photos=1)

    monkeypatch.setattr(cli, "InstagramPhotoCollector", FakeInstagramPhotoCollector)
    stdout = StringIO()
    stderr = StringIO()

    code = cli.main(
        [*_valid_args(tmp_path), "--verbose"],
        stdout=stdout,
        stderr=stderr,
    )

    assert code == 0
    assert captured["account"] == "jormal"
    assert captured["verbose"] is True
    assert "progress: fake progress" in stderr.getvalue()
    assert "saved   1 photos" in stdout.getvalue()


def test_i_02_dispatcher_help_outputs_tool_usage() -> None:
    import subprocess

    repo_root = Path(__file__).resolve().parents[3]

    result = subprocess.run(
        ["./tools.py", "instagram-photo-collector", "--help"],
        cwd=repo_root,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "--account" in result.stdout
    assert "--verbose" in result.stdout
