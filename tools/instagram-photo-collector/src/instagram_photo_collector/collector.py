from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from time import sleep

import requests
from instagrapi import Client

from instagram_photo_collector.auth import authenticate
from instagram_photo_collector.client import InstagramClientAdapter
from instagram_photo_collector.config import load_credentials
from instagram_photo_collector.errors import (
    NetworkError,
    PartialFailureError,
    RateLimitError,
)
from instagram_photo_collector.models import (
    CollectionRequest,
    DownloadCandidate,
    RunSummary,
)
from instagram_photo_collector.pagination import scan_media
from instagram_photo_collector.retry import retry_network, suppress_successful_stderr
from instagram_photo_collector.storage import StorageError, download_candidate

TOOL_DIR = Path(__file__).resolve().parents[2]
DEFAULT_ENV_PATH = TOOL_DIR / ".env"
DEFAULT_SESSION_PATH = Path.home() / ".cache/instagram-photo-collector/session.json"
DOWNLOAD_PROGRESS_INTERVAL = 10


class InstagramPhotoCollector:
    def __init__(
        self,
        *,
        env_path: Path = DEFAULT_ENV_PATH,
        session_path: Path = DEFAULT_SESSION_PATH,
        client: object | None = None,
        logger: Callable[[str], None] | None = None,
        verbose: bool = False,
    ) -> None:
        self._env_path = env_path
        self._session_path = session_path
        self._client = client or Client()
        self._logger = logger
        self._verbose = verbose

    def _log(self, message: str) -> None:
        if self._logger is not None:
            self._logger(message)

    def _log_verbose(self, message: str) -> None:
        if self._verbose:
            self._log(message)

    def _log_download_progress(
        self,
        *,
        index: int,
        total: int,
        saved: int,
        skipped: int,
        failed: int,
    ) -> None:
        if total == 0:
            return
        if index == total or index % DOWNLOAD_PROGRESS_INTERVAL == 0:
            self._log(
                f"downloaded {index}/{total} photos "
                f"(saved={saved}, skipped={skipped}, failed={failed})",
            )

    def run(self, request: CollectionRequest) -> RunSummary:
        self._log("loading credentials")
        credentials = load_credentials(self._env_path)
        self._log("authenticating session")
        client = authenticate(self._client, credentials, self._session_path)
        adapter = InstagramClientAdapter(client)
        self._log(f"looking up account={request.account}")
        profile = suppress_successful_stderr(
            lambda: adapter.lookup_user(request.account),
        )
        self._log(
            "fetching posts "
            f"range=[{request.from_time.isoformat()}, {request.to_time.isoformat()}]",
        )
        scan = suppress_successful_stderr(
            lambda: scan_media(
                client,
                profile.user_id,
                request.from_time,
                request.to_time,
                request.quality,
                logger=self._log,
            ),
        )
        total = len(scan.candidates)
        self._log(
            f"queued {total} photo downloads from {scan.posts_in_range} posts "
            f"(videos skipped={scan.skipped_videos})",
        )
        saved = 0
        skipped = 0
        failed = 0
        for index, candidate in enumerate(scan.candidates, start=1):
            try:
                result = _download_with_retry(request.out_dir, candidate)
            except Exception:
                failed += 1
                self._log_verbose(
                    f"download {index}/{total} failed: "
                    f"{candidate.code}_{candidate.index:02d}",
                )
                self._log_download_progress(
                    index=index,
                    total=total,
                    saved=saved,
                    skipped=skipped,
                    failed=failed,
                )
                continue
            if result.status == "saved":
                saved += 1
            elif result.status == "skipped":
                skipped += 1
            self._log_verbose(
                f"download {index}/{total} {result.status}: {result.path.name}",
            )
            self._log_download_progress(
                index=index,
                total=total,
                saved=saved,
                skipped=skipped,
                failed=failed,
            )
        if failed:
            raise PartialFailureError(saved_count=saved, failed_count=failed)
        return RunSummary(
            fetched_posts=scan.posts_in_range,
            saved_photos=saved,
            skipped_photos=skipped,
            skipped_videos=scan.skipped_videos,
            warnings=scan.warnings,
        )


def _download_with_retry(out_dir: Path, candidate: DownloadCandidate):
    def operation():
        try:
            return download_candidate(out_dir, candidate)
        except requests.RequestException as exc:
            raise NetworkError(str(exc)) from exc
        except StorageError as exc:
            if "HTTP 429" in str(exc):
                raise RateLimitError(str(exc)) from exc
            raise

    return retry_network(operation, sleep=sleep)
