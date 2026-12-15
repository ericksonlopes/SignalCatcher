import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from yt_dlp.networking.exceptions import HTTPError

from src.modules.youtube.infrastructure.services import youtube_scraper


class YoutubeScraperOptionsTest(unittest.TestCase):
    def test_download_prefers_direct_mp4_stream_over_hls_at_1080p(self):
        formats = [
            {
                "format_id": "140",
                "ext": "m4a",
                "vcodec": "none",
                "acodec": "aac",
                "protocol": "https",
            },
            {
                "format_id": "399",
                "ext": "mp4",
                "vcodec": "av01",
                "acodec": "none",
                "protocol": "https",
                "height": 1080,
                "tbr": 1500,
            },
            {
                "format_id": "616",
                "ext": "mp4",
                "vcodec": "vp9",
                "acodec": "none",
                "protocol": "m3u8_native",
                "height": 1080,
                "tbr": 8800,
            },
        ]
        for stream in formats:
            stream["url"] = f"https://example.test/{stream['format_id']}"

        def extract(ydl, url, *, download):
            result = ydl.process_ie_result(
                {"id": "hnek7QdoErM", "title": "Video", "webpage_url": url, "formats": formats},
                download=False,
            )
            self.assertEqual(result["format_id"], "399+140")
            Path(ydl.prepare_filename(result)).write_bytes(b"complete")
            return result

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(
                youtube_scraper.YoutubeDL, "extract_info", autospec=True, side_effect=extract
            ),
        ):
            service = youtube_scraper.YouTubeScraperService(Mock())
            service.download_video(
                "https://www.youtube.com/watch?v=hnek7QdoErM", "hnek7QdoErM", "channel", directory
            )

    def test_http_416_reextracts_media_once_without_resuming_the_old_file(self):
        attempts = []

        def extract(ydl, url, *, download):
            self.assertTrue(download)
            self.assertFalse(ydl.params["continuedl"])
            scratch = Path(ydl.params["outtmpl"]["default"]).parent
            self.assertEqual(list(scratch.iterdir()), [])
            attempts.append(scratch)
            if len(attempts) == 1:
                (scratch / "old-fragment.mp4").write_bytes(b"partial")
                try:
                    raise HTTPError(Mock(status=416, reason="Requested range not satisfiable"))
                except HTTPError as error:
                    ydl.report_error(f"unable to download video data: {error}")
            downloaded = scratch / "fresh.mp4"
            downloaded.write_bytes(b"complete")
            return {"requested_downloads": [{"filepath": str(downloaded)}]}

        guard = Mock()
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(
                youtube_scraper.YoutubeDL, "extract_info", autospec=True, side_effect=extract
            ),
        ):
            channel = Path(directory) / "channel"
            channel.mkdir()
            final = channel / "fresh.mp4"
            final.write_bytes(b"previous complete download")
            service = youtube_scraper.YouTubeScraperService(Mock())
            path = service.download_video(
                "https://www.youtube.com/watch?v=hnek7QdoErM",
                "hnek7QdoErM",
                "channel",
                directory,
                progress_guard=guard,
            )
            self.assertEqual(Path(path), final.resolve())
            self.assertEqual(final.read_bytes(), b"complete")
            self.assertEqual(list(channel.iterdir()), [final])

        self.assertEqual(Path(path).name, "fresh.mp4")
        self.assertEqual(len(attempts), 2)
        self.assertNotEqual(attempts[0], attempts[1])
        self.assertEqual(guard.call_count, 3)

    def test_download_falls_back_to_separate_webm_streams_up_to_1080p(self):
        formats = [
            {"format_id": "251", "ext": "webm", "vcodec": "none", "acodec": "opus"},
            {"format_id": "247", "ext": "webm", "vcodec": "vp9", "acodec": "none", "height": 720},
            {"format_id": "313", "ext": "webm", "vcodec": "vp9", "acodec": "none", "height": 2160},
        ]
        for stream in formats:
            stream["url"] = f"https://example.test/{stream['format_id']}.webm"

        def simulate_download(ydl, url, *, download):
            self.assertTrue(download)
            result = ydl.process_ie_result(
                {"id": "Q64uB03XZl8", "title": "Video", "webpage_url": url, "formats": formats},
                download=False,
            )
            self.assertEqual(result["format_id"], "247+251")
            Path(ydl.prepare_filename(result)).write_bytes(b"complete")
            return result

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(
                youtube_scraper.YoutubeDL,
                "extract_info",
                autospec=True,
                side_effect=simulate_download,
            ),
        ):
            service = youtube_scraper.YouTubeScraperService(Mock())
            path = service.download_video(
                "https://www.youtube.com/watch?v=Q64uB03XZl8", "Q64uB03XZl8", "channel", directory
            )
            self.assertEqual(Path(path).name, "Q64uB03XZl8_Video.webm")

    def test_project_root_cookies_are_loaded_independently_of_working_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            cookies = root / "cookies.txt"
            cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
            scraper = root / "src/modules/youtube/infrastructure/services/youtube_scraper.py"
            with patch.object(youtube_scraper, "__file__", str(scraper)):
                options = youtube_scraper.YouTubeScraperService._get_common_ydl_opts()
            self.assertEqual(options["cookiefile"], str(cookies))
            cookies.unlink()
            with patch.object(youtube_scraper, "__file__", str(scraper)):
                options = youtube_scraper.YouTubeScraperService._get_common_ydl_opts()
            self.assertNotIn("cookiefile", options)

    def test_https_certificates_are_verified(self):
        options = youtube_scraper.YouTubeScraperService._get_common_ydl_opts()
        self.assertFalse(options.get("nocheckcertificate", False))

    def test_youtube_uses_upstream_player_defaults_and_bundled_challenge_solver(self):
        options = youtube_scraper.YouTubeScraperService._get_common_ydl_opts()
        self.assertNotIn("extractor_args", options)
        self.assertNotIn("remote_components", options)
        self.assertIn("node", options["js_runtimes"])
