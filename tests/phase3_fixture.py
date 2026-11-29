"""External-boundary fixtures for the real daily command and snapshot writer."""

import json
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from functools import partial
from unittest.mock import patch

from pipeline.db import get_db, insert_document
from pipeline.kp_daily import run_daily
from pipeline.kp_recording import prepare_recording
from pipeline.kp_videos import BODY_SLUG, TELVUE_PLAYER_BASE_URL, TELVUE_PROVIDER, MeetingVideo
from pipeline.source_checks import SourceCheckResult
from pipeline.terra_runner import run_document_job_locked
from tests.rehearse_phase1 import FixtureAccount, fixture_renderer, write_pdf


class DailyFixture:
    def __init__(self, root):
        self.source = root / "source.db"
        self.output = root / "preview"
        get_db(str(self.source)).close()
        self.now = datetime(2026, 11, 28, 16, tzinfo=UTC)
        self.start = date(2026, 11, 28)
        self.docs = []
        self.videos = [self.video("2026-01-01", "100")]
        self.calls = []
        self.mail = []
        self.used = [52, 36]
        self.fail_generation = False
        self.fail_mail = False
        self.fail_discovery = False
        self.fallback = False
        self.model = partial(
            run_document_job_locked,
            executable="fixture",
            renderer=fixture_renderer,
            generator=self.generate,
            account_factory=self.account,
            generation_mode="saved-response-replay",
        )

    @staticmethod
    def video(day, identity="200"):
        title = f"KP School Committee Meeting - {date.fromisoformat(day):%B %d, %Y}"
        return MeetingVideo(
            title,
            identity,
            f"{TELVUE_PLAYER_BASE_URL}/media/{identity}",
            day,
            video_provider=TELVUE_PROVIDER,
        )

    def document(self, day, suffix="agenda", title="Committee Agenda", body=BODY_SLUG):
        self.docs.append(
            dict(
                body_slug=body,
                meeting_date=day,
                doc_type="Agenda",
                title=title,
                source_url=f"https://www.kingphilip.org/{day}-{suffix}.pdf",
                document_format="text_pdf",
            )
        )

    def importer(self, *, db_path, bodies, **kwargs):
        assert tuple(bodies) == (BODY_SLUG,)
        if self.fail_discovery:
            raise RuntimeError("fixture listing unavailable")
        with closing(get_db(db_path)) as db:
            for row in self.docs:
                if not db.fetchone(
                    "SELECT id FROM documents WHERE source_url = ?", (row["source_url"],)
                ):
                    insert_document(db, row)
        return [
            SourceCheckResult(
                "fixture", "fixture", "fixture", BODY_SLUG, documents_found=max(1, len(self.docs))
            )
        ]

    def account(self, executable):
        account = FixtureAccount(executable)
        account.used = self.used
        if self.used is None:
            account.observe = lambda: {"available": False}
        return account

    def generate(self, run_dir, prompt, images, executable, timeout):
        self.calls.append({"prompt": prompt, "images": len(images), "run": str(run_dir)})
        if self.fail_generation:
            return 1
        (run_dir / "summary.md").write_text(
            "## Synthetic meeting coverage\n\nFixture discussion and source update.",
            encoding="utf-8",
        )
        return 0

    def prepare(self, video, output, run_dir):
        playlist = dict(
            title=video.title,
            mediaid=f"medium/{video.provider_id}",
            duration=20,
            tracks=[] if self.fallback else [dict(kind="captions", file="/en.vtt", srclang="en")],
        )

        def fetch(url):
            if url == video.source_url:
                return f"Player.setupData['playlist'] = {json.dumps([playlist])};".encode()
            return b"WEBVTT\n\n00:00:00.000 --> 00:00:20.000\nFixture discussion."

        def transcribe(playlist, directory, duration, timings):
            media = directory / "media"
            media.mkdir()
            (media / "chunk-000.flac").write_bytes(b"fixture audio")
            (media / "chunks.csv").write_text("fixture", encoding="utf-8")
            timings.update(audio_acquisition_seconds=0, transcription_seconds=0)
            return dict(
                audio_seconds=20,
                chunks=[dict(chunk="chunk-000.flac", offset=0, duration=20, segments=1)],
                segments=[dict(start=0, end=20, text="Fixture discussion.")],
            )

        return prepare_recording(video, output, run_dir, fetch=fetch, transcribe=transcribe)

    def send(self, messages):
        if self.fail_mail:
            raise RuntimeError("fixture SMTP unavailable")
        self.mail.append(messages)

    def run(self, offset=0, **kwargs):
        instant = self.now + timedelta(days=offset)
        with patch("pipeline.terra_runner.utc_now", return_value=instant.isoformat()):
            return run_daily(
                self.source,
                self.output,
                start_date=self.start,
                now=instant,
                importer=self.importer,
                list_videos=lambda: self.videos,
                fetch=write_pdf,
                prepare=self.prepare,
                run_model=kwargs.pop("run_model", self.model),
                send=self.send,
                **kwargs,
            )

    def state(self):
        return json.loads((self.output / "kp-daily-state.json").read_text(encoding="utf-8"))
