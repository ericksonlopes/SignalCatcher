import re
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import requests
from yt_dlp import YoutubeDL
from yt_dlp.networking.exceptions import HTTPError
from yt_dlp.utils import DownloadError

from src.core.config.settings import settings
from src.core.logger.interfaces import ILogger
from src.core.utils.file_utils import sanitize_path_parts
from src.modules.youtube.domain.entities.youtube_video_dto import YouTubeVideoDTO
from src.modules.youtube.domain.exceptions import ScraperError
from src.modules.youtube.domain.interfaces.services.scraper import IYouTubeScraper


class YouTubeScraperService(IYouTubeScraper):
    def __init__(self, logger: ILogger):
        self.logger = logger

    @staticmethod
    def _get_common_ydl_opts() -> dict:
        opts: dict = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": "in_playlist",
            "ignoreerrors": True,
            "source_address": "0.0.0.0",
            "js_runtimes": {"deno": {}, "node": {}},
            # Network Resilience
            "geo_bypass": True,
            "socket_timeout": 30,
            # Mimic a modern browser to avoid blocks
            "http_headers": {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/123.0.0.0 Safari/537.36"
                ),
                "Accept": (
                    "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/"
                    "webp,*/*;q=0.8"
                ),
                "Accept-Language": "en-US,en;q=0.5",
                "Referer": "https://www.google.com/",
            },
            # Internal yt-dlp retries
            "retries": 10,
            "fragment_retries": 10,
        }

        # Supply the authenticated session when a cookie file is configured.
        cookies_path = Path(__file__).resolve().parents[5] / "cookies.txt"
        if cookies_path.is_file():
            opts["cookiefile"] = str(cookies_path)

        return opts

    @staticmethod
    def _parse_channel_entries(
        entries: Iterable[Any], default_channel: str = ""
    ) -> list[YouTubeVideoDTO]:
        videos = []
        for entry in entries:
            if not entry:
                continue

            video_id = entry.get("id")
            if not video_id:
                continue

            videos.append(
                YouTubeVideoDTO(
                    id=video_id,
                    title=entry.get("title"),
                    url=entry.get("url") or f"https://www.youtube.com/watch?v={video_id}",
                    channel=entry.get("channel") or entry.get("uploader") or default_channel,
                )
            )
        return videos

    def _run_with_retry(self, func, retries=3, delay=2):
        for attempt in range(retries):
            try:
                return func()
            except Exception as e:
                if attempt == retries - 1:
                    raise
                self.logger.warning(
                    f"Attempt {attempt + 1} failed: {e}. Retrying in {delay} seconds...",
                    context={"attempt": attempt + 1, "error": str(e)},
                )
                time.sleep(delay)
        return None

    def extract_channel_videos(self, channel_url: str) -> list[YouTubeVideoDTO]:
        """Extracts all videos from a YouTube channel with metadata.

        Returns a list of YouTubeVideoDTO objects.
        Uses extract_flat to avoid downloading any video content.
        """
        self.logger.debug(
            f"Starting channel video extraction for {channel_url}",
            context={"channel_url": channel_url},
        )

        # Normalize: ensure URL ends with /videos for complete listing
        normalized_url = channel_url.rstrip("/")
        if not normalized_url.endswith("/videos"):
            normalized_url = f"{normalized_url}/videos"

        def _extract():
            ydl_opts = self._get_common_ydl_opts()
            ydl_opts.update({"extract_flat": "in_playlist", "ignore_unavailable": True})

            with YoutubeDL(ydl_opts) as ydl:
                channel_info = ydl.extract_info(normalized_url, download=False)
                if not channel_info or "entries" not in channel_info:
                    extracted_channel_name = channel_info.get("channel", "") if channel_info else ""
                    return [], extracted_channel_name

                extracted_channel_name = (
                    channel_info.get("channel") or channel_info.get("uploader") or ""
                )
                extracted_videos = self._parse_channel_entries(
                    channel_info["entries"], default_channel=extracted_channel_name
                )
                return extracted_videos, extracted_channel_name

        try:
            videos, channel_name = self._run_with_retry(_extract)

            self.logger.debug(
                f"Channel videos extracted successfully. "
                f"Channel: {channel_name} | Count: {len(videos)}",
                context={"channel_name": channel_name, "video_count": len(videos)},
            )
            return videos
        except Exception as e:
            self.logger.error(
                f"Channel extraction failed for {channel_url}",
                context={"channel_url": channel_url, "error": str(e)},
            )
            raise

    def extract_channel_info(self, channel_url: str) -> dict:
        """Extracts metadata from a YouTube channel."""
        self.logger.debug(
            f"Starting channel info extraction for {channel_url}",
            context={"channel_url": channel_url},
        )

        def _extract():
            ydl_opts = self._get_common_ydl_opts()
            # Use extract_flat to fetch channel metadata quickly
            ydl_opts.update({"extract_flat": True, "ignoreerrors": False})

            with YoutubeDL(ydl_opts) as ydl:
                info_dict = ydl.extract_info(channel_url, download=False)
                if not info_dict:
                    raise ScraperError("Failed to extract channel information.")

                thumbnails = info_dict.get("thumbnails", [])
                avatar_url = (
                    thumbnails[-1]["url"] if thumbnails and "url" in thumbnails[-1] else None
                )

                uploader_id = info_dict.get("uploader_id") or info_dict.get("id")
                if uploader_id and uploader_id.startswith("@"):
                    uploader_id = uploader_id[1:]

                return {
                    "id": uploader_id,
                    "title": info_dict.get("title") or info_dict.get("channel"),
                    "description": info_dict.get("description"),
                    "url": channel_url,
                    "channel_url": info_dict.get("channel_url"),
                    "avatar_url": avatar_url,
                    "thumbnails": thumbnails,
                }

        try:
            return self._run_with_retry(_extract)
        except Exception as e:
            self.logger.error(
                f"Channel info extraction failed for {channel_url}",
                context={"channel_url": channel_url, "error": str(e)},
            )
            raise

    def extract_video_info(self, video_url: str) -> YouTubeVideoDTO:
        """Extracts metadata from a single YouTube video.

        Returns a YouTubeVideoDTO containing video metadata.
        Uses YouTube oEmbed API to avoid bot blocks and extract_flat issues.
        """
        self.logger.debug(
            f"Starting video extraction for {video_url}",
            context={"video_url": video_url},
        )

        def _extract():

            oembed_url = f"https://www.youtube.com/oembed?url={video_url}&format=json"
            response = requests.get(oembed_url, timeout=10)

            if response.status_code != 200:
                raise ScraperError(f"oEmbed extraction failed: HTTP {response.status_code}.")

            data = response.json()

            # Extract 11-character video ID from URL
            match = re.search(r"(?:v=|\/)([0-9A-Za-z_-]{11})", video_url)
            video_id = match.group(1) if match else "unknown_id"

            return YouTubeVideoDTO(
                id=video_id,
                title=data.get("title"),
                channel=data.get("author_name") or "YouTube",
                url=video_url,
            )

        try:
            return self._run_with_retry(_extract)
        except Exception as e:
            self.logger.error(
                f"Video extraction failed for {video_url}",
                context={"video_url": video_url, "error": str(e)},
            )
            raise

    def extract_metadata(self, video_url: str) -> dict:
        """Extracts detailed metadata from a single YouTube video.

        Returns a dict containing detailed metadata.
        Uses yt-dlp to extract full video information without downloading.
        """
        self.logger.debug(
            f"Starting metadata extraction for {video_url}",
            context={"video_url": video_url},
        )

        def _extract():
            ydl_opts = self._get_common_ydl_opts()
            # For metadata extraction, we don't want extract_flat, we want full info
            # We set ignoreerrors to False so yt-dlp raises the actual bot block error
            ydl_opts.update({"extract_flat": False, "skip_download": True, "ignoreerrors": False})

            with YoutubeDL(ydl_opts) as ydl:
                info_dict = ydl.extract_info(video_url, download=False)
                if not info_dict:
                    raise ScraperError("Failed to extract video information.")

                return info_dict

        try:
            return self._run_with_retry(_extract)
        except Exception as e:
            self.logger.error(
                f"Metadata extraction failed for {video_url}",
                context={"video_url": video_url, "error": str(e)},
            )
            raise

    def extract_playlist_videos(self, playlist_url: str) -> tuple[list[YouTubeVideoDTO], str]:
        """Extracts all videos from a YouTube playlist.

        Returns a tuple of (list of YouTubeVideoDTO objects, playlist title).
        Uses extract_flat to avoid downloading any video content.
        """
        self.logger.debug(
            f"Starting playlist video extraction for {playlist_url}",
            context={"playlist_url": playlist_url},
        )

        def _extract():
            ydl_opts = self._get_common_ydl_opts()
            ydl_opts.update({"extract_flat": "in_playlist", "ignore_unavailable": True})

            with YoutubeDL(ydl_opts) as ydl:
                playlist_info = ydl.extract_info(playlist_url, download=False)
                if not playlist_info or "entries" not in playlist_info:
                    return [], ""

                playlist_title = playlist_info.get("title") or "Unknown Playlist"
                playlist_channel = (
                    playlist_info.get("channel") or playlist_info.get("uploader") or ""
                )
                return (
                    self._parse_channel_entries(
                        playlist_info["entries"], default_channel=playlist_channel
                    ),
                    playlist_title,
                )

        try:
            videos, playlist_title = self._run_with_retry(_extract)

            self.logger.debug(
                f"Playlist videos extracted successfully. "
                f"Count: {len(videos)} | Title: {playlist_title}",
                context={"playlist_url": playlist_url, "video_count": len(videos)},
            )
            return videos, playlist_title
        except Exception as e:
            self.logger.error(
                f"Playlist extraction failed for {playlist_url}",
                context={"playlist_url": playlist_url, "error": str(e)},
            )
            raise

    def download_video(
        self,
        url: str,
        content_id: str,
        origin: str,
        output_path: str,
        progress_guard: Callable[[], None] | None = None,
    ) -> str:
        self.logger.debug(f"Starting download for {url} to {output_path}")

        parts = sanitize_path_parts(origin)
        root = Path(output_path).resolve()
        directory = root.joinpath(*parts).resolve()
        if not directory.is_relative_to(root):
            raise ValueError("Download path is outside the downloads directory.")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", content_id):
            raise ValueError("Invalid content identifier for download.")
        directory.mkdir(parents=True, exist_ok=True)

        ydl_opts = self._get_common_ydl_opts()
        # Override specific opts for downloading
        ydl_opts.update(
            {
                "format": (
                    "bestvideo[height<=1080][ext=mp4][protocol=https]+bestaudio[ext=m4a][protocol=https]/"
                    "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/"
                    "best[height<=1080][ext=mp4]/best[ext=mp4]/best/"
                    "bestvideo[height<=1080]+bestaudio/bestvideo+bestaudio"
                ),
                "extract_flat": False,
                "skip_download": False,
                "ignoreerrors": False,
                # Write straight to the final filename instead of downloading to a
                # ".part" file and renaming at the end. The downloads volume is an
                # ntfs-3g (FUSE) mount shared over Samba, where that final rename
                # intermittently fails with ENOENT and throws away a finished
                # download. Skipping the rename removes that failure mode.
                "nopart": True,
                "overwrites": True,
                "continuedl": False,
            }
        )

        # Only pass ffmpeg_location when configured. This used to be hardcoded to a
        # WinGet path on one Windows machine, which is meaningless in the Linux
        # container; omitting the key lets yt-dlp find ffmpeg on PATH.
        if settings.FFMPEG_LOCATION:
            ydl_opts["ffmpeg_location"] = settings.FFMPEG_LOCATION

        if progress_guard:
            ydl_opts["progress_hooks"] = [lambda _: progress_guard()]
            ydl_opts["postprocessor_hooks"] = [lambda _: progress_guard()]

        try:
            return self._download_file(url, content_id, directory, ydl_opts, progress_guard)
        except DownloadError as error:
            cause = error.exc_info[1] if error.exc_info else None
            if not (isinstance(cause, HTTPError) and cause.status == 416):
                raise
            self.logger.warning("YouTube rejected the byte range; retrying with a fresh media URL.")
            return self._download_file(url, content_id, directory, ydl_opts, progress_guard)

    @staticmethod
    def _download_file(
        url: str,
        content_id: str,
        directory: Path,
        ydl_opts: dict,
        progress_guard: Callable[[], None] | None,
    ) -> str:
        if progress_guard:
            progress_guard()
        # The fragment downloader can append to old media even with continuedl=False.
        # A fresh directory isolates each attempt and keeps partials out of the library.
        with TemporaryDirectory(prefix=f".download-{content_id}-", dir=directory) as temp:
            scratch = Path(temp).resolve()
            options = {**ydl_opts, "outtmpl": str(scratch / f"{content_id}_%(title)s.%(ext)s")}
            with YoutubeDL(options) as ydl:
                info_dict = ydl.extract_info(url, download=True)
                if not info_dict:
                    raise ScraperError("Failed to download video or extract info.")

                downloads = info_dict.get("requested_downloads")
                filename = (
                    downloads[0]["filepath"]
                    if downloads
                    else info_dict.get("_filename") or ydl.prepare_filename(info_dict)
                )
            source = Path(filename).resolve()
            if source.parent != scratch or not source.is_file() or not source.stat().st_size:
                raise ScraperError("yt-dlp did not produce a complete download file.")
            if progress_guard:
                progress_guard()
            return str(source.replace(directory / source.name))
