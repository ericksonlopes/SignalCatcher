import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.modules.youtube.infrastructure.services import youtube_scraper


class YoutubeScraperOptionsTest(unittest.TestCase):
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
