import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from api.automatic_summary import PREVIEW_ROOT
from scripts.export_kp_site import export_site
from tests.phase3_fixture import DailyFixture


class StaticExportTests(unittest.TestCase):
    def test_export_only_reader_content_with_working_internal_links(self):
        PREVIEW_ROOT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=PREVIEW_ROOT) as directory:
            root = Path(directory)
            fixture = DailyFixture(root)
            fixture.document("2030-12-01")
            fixture.videos.append(fixture.video("2026-11-28"))
            fixture.run()
            output = root / "export"
            result = export_site(fixture.output, output)
            self.assertEqual(result["meetings"], 2)
            self.assertFalse(list(output.rglob("*.db")))
            self.assertFalse(list(output.rglob("transcript.json")))
            self.assertFalse(list(output.rglob("source.json")))
            index = json.loads((output / "static/meetings.json").read_text(encoding="utf-8"))
            self.assertEqual(len(index), 2)
            self.assertTrue(
                all(set(item) == {"id", "label", "day", "status", "url", "text"} for item in index)
            )
            for path in output.rglob("*.html"):
                html = path.read_text(encoding="utf-8")
                self.assertNotIn("http://testserver", html)
                self.assertNotIn("Private local preview", html)
                soup = BeautifulSoup(html, "html.parser")
                for link in soup.select("a[href],link[href],script[src]"):
                    url = link.get("href") or link.get("src")
                    parsed = urlsplit(url)
                    if parsed.scheme or parsed.netloc or not parsed.path.startswith("/"):
                        continue
                    target = output / parsed.path.lstrip("/")
                    self.assertTrue(target.is_file() or (target / "index.html").is_file(), url)
            self.assertIn("kp-hosted.js", (output / "search/index.html").read_text())
            self.assertIn("kp-hosted.js", (output / "corrections/index.html").read_text())
            with self.assertRaises(FileExistsError):
                export_site(fixture.output, output)

    def test_export_cannot_overwrite_processing_directory(self):
        with self.assertRaises(ValueError):
            export_site(PREVIEW_ROOT, PREVIEW_ROOT)
