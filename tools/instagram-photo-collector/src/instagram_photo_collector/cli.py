from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol, TextIO

from instagram_photo_collector.collector import InstagramPhotoCollector
from instagram_photo_collector.models import CollectionRequest, RunSummary

QUALITY_CHOICES = ("original", "low")


class Collector(Protocol):
    def run(self, request: CollectionRequest) -> RunSummary: ...


def _parse_datetime(
    value: str,
    parser: argparse.ArgumentParser,
    field: str,
) -> datetime:
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        parser.error(f"{field} must be an ISO 8601 datetime with timezone")
    if parsed.tzinfo is None:
        parser.error(f"{field} must include timezone")
    return parsed.astimezone(UTC)


def _writable_directory(path: Path) -> bool:
    try:
        mode = path.stat().st_mode
    except OSError:
        return False
    return bool(mode & 0o222) and os.access(path, os.W_OK)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="instagram-photo-collector",
        description="Collect Instagram photos for an inclusive date range.",
    )
    parser.add_argument("--account", required=True, help="Target Instagram username.")
    parser.add_argument(
        "--from",
        dest="from_raw",
        required=True,
        help="Start ISO 8601 time.",
    )
    parser.add_argument("--to", dest="to_raw", required=True, help="End ISO 8601 time.")
    parser.add_argument("--out", required=True, help="Existing output directory.")
    parser.add_argument(
        "--quality",
        choices=QUALITY_CHOICES,
        default="original",
        help="Photo quality to select from observed media versions.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print per-file download progress.",
    )
    return parser


def _make_progress_logger(stream: TextIO) -> Callable[[str], None]:
    def log(message: str) -> None:
        print(f"progress: {message}", file=stream, flush=True)

    return log


class _DefaultCollector:
    def __init__(self, *, logger: Callable[[str], None], verbose: bool) -> None:
        self._logger = logger
        self._verbose = verbose

    def run(self, request: CollectionRequest) -> RunSummary:
        return InstagramPhotoCollector(
            logger=self._logger,
            verbose=self._verbose,
        ).run(request)


def _format_summary(request: CollectionRequest, summary: RunSummary) -> str:
    from_text = request.from_time.isoformat().replace("+00:00", "Z")
    to_text = request.to_time.isoformat().replace("+00:00", "Z")
    return "\n".join(
        [
            (
                f"account={request.account} range=[{from_text}, {to_text}] "
                f"quality={request.quality}"
            ),
            f"fetched {summary.fetched_posts} posts in range",
            f"saved   {summary.saved_photos} photos",
            f"skipped {summary.skipped_photos} photos (already on disk)",
            f"skipped {summary.skipped_videos} videos",
        ],
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    collector_factory: Callable[[], Collector] | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    parser = build_parser()

    def exit_parser(status: int = 0, message: str | None = None) -> None:
        if message:
            stderr.write(message)
        raise SystemExit(status)

    def print_message(message: str | None, file: TextIO | None = None) -> None:
        target = stderr if file is sys.stderr else stdout
        target.write(message or "")

    parser.exit = exit_parser
    parser._print_message = print_message

    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
        if not args.account:
            parser.error("--account must not be empty")
        from_time = _parse_datetime(args.from_raw, parser, "--from")
        to_time = _parse_datetime(args.to_raw, parser, "--to")
        if not from_time < to_time:
            parser.error("--from must be earlier than --to")
        out_dir = Path(args.out).expanduser()
        if not out_dir.exists():
            parser.error("--out directory must exist")
        if not out_dir.is_dir():
            parser.error("--out must be a directory")
        if not _writable_directory(out_dir):
            parser.error("--out must be writable")
    except SystemExit as exc:
        return int(exc.code or 0)

    request = CollectionRequest(
        account=args.account,
        from_time=from_time,
        to_time=to_time,
        out_dir=out_dir,
        quality=args.quality,
    )
    if collector_factory is None:
        collector = _DefaultCollector(
            logger=_make_progress_logger(stderr),
            verbose=args.verbose,
        )
    else:
        collector = collector_factory()
    try:
        summary = collector.run(request)
    except Exception as exc:
        print(f"error: {exc}", file=stderr)
        return 1
    print(_format_summary(request, summary), file=stdout)
    return 0
