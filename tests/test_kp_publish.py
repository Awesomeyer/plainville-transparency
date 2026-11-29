import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from api.automatic_summary import PREVIEW_ROOT
from pipeline.terra_runner import single_writer
from scripts.publish_kp_site import SITE, publish
from tests.phase3_fixture import DailyFixture


class PublishTests(unittest.TestCase):
    def setUp(self):
        PREVIEW_ROOT.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=PREVIEW_ROOT)
        self.addCleanup(temp.cleanup)
        self.f = DailyFixture(Path(temp.name))
        self.f.videos.append(self.f.video("2026-11-28"))
        self.f.run()
        self.transport = Mock()

    def test_upload_and_matching_readback_without_generation_or_mutation(self):
        files = list(self.f.output.glob("meeting-*.json")) + [self.f.output / "pilot.db"]
        before = [file.read_bytes() for file in files]

        def put(url, **kwargs):
            self.assertEqual(url, SITE + "/__coverage/upload")
            self.assertFalse(kwargs["allow_redirects"])
            self.hash = hashlib.sha256(kwargs["data"]).hexdigest()
            return Mock(status_code=200, json=lambda: {"hash": self.hash, "unchanged": False})

        self.transport.put.side_effect = put
        self.transport.get.side_effect = lambda *args, **kwargs: Mock(
            status_code=200, json=lambda: {"hash": self.hash}
        )
        calls = len(self.f.calls)
        report = publish(
            self.f.output,
            service_token="fixture-service",
            upload_token="fixture-upload",
            transport=self.transport,
        )
        self.assertEqual(report["status"], "published")
        self.assertEqual(calls, len(self.f.calls))
        self.assertEqual(before, [file.read_bytes() for file in files])
        self.assertNotIn("fixture-service", str(report))

    def test_redirect_and_failed_readback_do_not_mark_success(self):
        for status in [302, 401, 500]:
            self.transport.put.return_value = Mock(status_code=status)
            with self.assertRaises(RuntimeError):
                publish(
                    self.f.output, service_token="s", upload_token="u", transport=self.transport
                )

        def put(url, **kwargs):
            return Mock(
                status_code=200, json=lambda: {"hash": hashlib.sha256(kwargs["data"]).hexdigest()}
            )

        self.transport.put.side_effect = put
        self.transport.get.return_value = Mock(status_code=200, json=lambda: {"hash": "wrong"})
        with self.assertRaises(RuntimeError):
            publish(self.f.output, service_token="s", upload_token="u", transport=self.transport)
        self.assertIn("failed", (self.f.output / "kp-site-publish-report.json").read_text())

    def test_process_writer_lock_prevents_overlapping_upload(self):
        with single_writer(self.f.output):
            with self.assertRaises(FileExistsError):
                publish(
                    self.f.output, service_token="s", upload_token="u", transport=self.transport
                )
        self.transport.put.assert_not_called()
