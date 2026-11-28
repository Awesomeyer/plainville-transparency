# v3.6 Recording Transcription Design

> Historical architecture note. For current work, use [ADR 002](adr-002-v3-6-video-transcripts.md),
> the [implementation plan](v3-6-video-transcripts-implementation-plan.md), and the
> [verification/risk plan](v3-6-video-transcripts-verification-and-risk.md). The current
> v3.6 boundary includes the bounded automatic private path approved by the 2026-09-05 ADR
> 002 amendment. Full-meeting processing and public Early Reads remain excluded.

Status: proposed next-version design

Date: 2026-05-21

## Purpose

v3.6 adds a separate recording-intelligence lane to Plainville Transparency. The goal is
to understand what happened in priority meetings before approved minutes are posted.

This is intentionally a new version boundary, not a v3.5 feature expansion. v3.5 is the
verified monitoring loop: source checks, agendas/minutes/packets, summaries, alerts,
weekly digest, local site, and links to newly discovered KP videos. v3.6 starts only after
that loop has had some time in real use.

## Problem

Minutes can lag behind meetings by weeks or months. Draft minutes may appear earlier in
packets, but they are not consistently easy to notice or compare. Recordings are often the
best timely source for what actually happened.

The user need is not a full public video archive. The user need is:

- know that a recording exists,
- get a useful transcript or summary when it matters,
- see timestamps for important moments,
- preserve enough provenance to trust the result,
- avoid turning the project into a high-maintenance media pipeline.

## Version Boundary

### v3.5 Owns

- Priority source health checks.
- Agenda/minutes/packet import.
- AI document summaries.
- KP Policy Subcommittee alert.
- Weekly private digest.
- Local read-only site.
- KP video discovery and "new video posted" digest links.

### v3.6 Owns

- Recording source health.
- Recording-to-meeting matching.
- Transcript generation or caption ingestion.
- Timestamped meeting summaries.
- Recording summary inclusion in digest.
- Minutes-lag comparison when enough evidence exists.

## Initial Scope

Start with King Philip School Committee only.

Reasons:

- KP video source discovery is already known.
- Wrentham Cable 8 currently exposes a Dacast playlist.
- KP minutes lag has direct civic value.
- The first source has a public, testable path without expanding to every town body.

Do not include Plainville School Committee or Select Board until the KP lane is proven.

Planning Board stays out unless recording discovery is trivial and low-maintenance.

## Source Model

Current KP video source:

- Page: `https://wrenthamcable8.com/kp-school-committee`
- Dacast playlist iframe:
  `https://iframe.dacast.com/playlist/e394ef04-ce46-333e-91d6-df499606453a/f0e875c7-3fef-da46-a98c-a9aa981b51a7`
- Playlist metadata endpoint:
  `https://playback.dacast.com/content/info?contentId={playlistContentId}&provider=universe`
- VOD metadata endpoint:
  `https://playback.dacast.com/content/info?contentId={vodContentId}&provider=universe`
- VOD access endpoint:
  `https://playback.dacast.com/content/access?contentId={vodContentId}&provider=universe`

Existing discovery artifact:

- `docs/kp-video-source-discovery-2026-05-21.md`

Existing implementation baseline:

- `pipeline.kp_videos`
- `meeting_videos` table
- `docs/verification-kp-video-digest-links-2026-05-21.md`

## Proposed Data Model

Keep recording data separate from document summaries.

Possible additions:

```sql
CREATE TABLE meeting_recordings (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_video_id    INTEGER REFERENCES meeting_videos(id),
    body_slug           TEXT NOT NULL,
    meeting_date        TEXT,
    title               TEXT NOT NULL,
    provider            TEXT NOT NULL,
    provider_id         TEXT NOT NULL,
    page_url            TEXT NOT NULL,
    playback_url        TEXT,
    thumbnail_url       TEXT,
    first_seen_at       TEXT NOT NULL DEFAULT (datetime('now')),
    last_seen_at        TEXT NOT NULL DEFAULT (datetime('now')),
    transcript_status   TEXT NOT NULL DEFAULT 'not_started'
                            CHECK (transcript_status IN (
                                'not_started',
                                'queued',
                                'caption_found',
                                'transcribed',
                                'failed',
                                'skipped'
                            )),
    transcript_path     TEXT,
    summary_path        TEXT,
    error_summary       TEXT
);

CREATE TABLE recording_segments (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    recording_id    INTEGER NOT NULL REFERENCES meeting_recordings(id),
    start_seconds   INTEGER NOT NULL,
    end_seconds     INTEGER NOT NULL,
    audio_path      TEXT,
    transcript_text TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
```

This may be simplified if `meeting_videos` is enough for recording identity. The key
principle is to keep transcripts and summaries file-backed so the SQLite DB does not become
a large media/transcript store.

Recommended local artifact layout:

```text
artifacts/recordings/
  king-philip-school-committee/
    2026-03-23/
      source.json
      transcript.raw.txt
      transcript.cleaned.md
      summary.timestamped.md
      segments/
        0000-0600.wav
        0600-1200.wav
```

## Processing Flow

1. Discover recordings.
   - Reuse the Dacast playlist source.
   - Normalize title and meeting date.
   - Store source metadata and provider IDs.

2. Match recordings to existing meetings/documents.
   - Match by `body_slug` and parsed `meeting_date`.
   - Preserve uncertain matches rather than forcing them.

3. Prefer captions if available.
   - Query Dacast VOD metadata.
   - Inspect subtitle/caption fields.
   - If captions exist, save them as the transcript source.

4. If no captions exist, transcribe audio.
   - Fetch HLS playback URL only when a recording is selected for processing.
   - Extract audio with `ffmpeg`.
   - Segment into resumable chunks.
   - Transcribe with API or local Whisper.
   - Save per-segment outputs and a stitched transcript.

5. Clean transcript lightly.
   - Correct obvious recurring local terms when certain.
   - Do not invent speaker names.
   - Keep a raw transcript copy.

6. Add best-effort speaker labels.
   - Label only when supported by introductions, agenda turns, chair handoffs, or direct
     address.
   - Use generic labels such as `Committee discussion` where names are uncertain.

7. Summarize by agenda section with timestamps.
   - Include votes, public comment themes, reports, budget/policy discussion, and executive
     session disposition.
   - Keep timestamps linked to the recording time.

8. Digest inclusion.
   - Add a concise section only when a new recording summary is available.
   - Example:

```text
Meeting recording summary available:
- KP School Committee, March 23, 2026
- Key topics: budget update, policy discussion, superintendent report
- Full timestamped summary: artifacts/.../summary.timestamped.md
```

## Commands

Proposed command surface:

```powershell
# Discover recording metadata only. No transcription.
uv run python -m pipeline.recordings discover --body "King Philip School Committee"

# Show candidate recordings that have no transcript yet.
uv run python -m pipeline.recordings queue --body "King Philip School Committee"

# Transcribe one selected recording.
uv run python -m pipeline.recordings transcribe --recording-id 123

# Summarize one completed transcript.
uv run python -m pipeline.recordings summarize --recording-id 123

# End-to-end dry-run: list what would happen.
uv run python -m pipeline.recordings --dry-run
```

Do not add this to the daily scheduler until manual commands have been proven.

## Verification Plan

First implementation slice should be read-only or metadata-only:

1. Add tests for Dacast playlist/VOD parsing using saved fixture HTML/JSON.
2. Add recording metadata tables and DB helper tests.
3. Add `pipeline.recordings discover --dry-run`.
4. Run discovery against live KP source and write a verification artifact.
5. Only then add audio extraction/transcription.

Transcription verification should use one recording first:

1. Confirm whether captions exist.
2. If no captions, extract a short audio slice before full transcription.
3. Transcribe only one segment.
4. Verify cost, runtime, quality, and resumability.
5. Decide whether to process the full meeting.

## Non-Goals

- No public transcript publishing in the first v3.6 slice.
- No automatic transcription of every video on first discovery.
- No full archive backfill until one fresh meeting is proven.
- No multi-body recording support until KP is proven.
- No live scheduler transcription jobs at first.
- No speaker diarization claims beyond best-effort labels.
- No replacing document summaries; recording summaries are additive.

## Risks

- HLS access URLs may expire and should not be stored as durable permanent links.
- Full meetings can be large and slow to process.
- Transcript quality may be poor for room audio.
- Speaker labels may be unreliable.
- API transcription may cost money or hit quota.
- Local transcription may be slow.
- Recording titles may not reliably match meeting dates.

## Open Questions

- Should v3.6 process only newly posted recordings, or allow one manual historical pilot?
- Should transcript artifacts live inside the repo, outside the repo, or in a local ignored
  artifacts folder?
- Should weekly digest include recording summaries by default, or only when the user asks
  for a recording to be processed?
- Should the first transcription backend be API transcription, local Whisper, or a fallback
  chain?
- Should the system compare recording summaries to later approved minutes?

## Recommended Next Step

Do not implement v3.6 immediately. Let v3.5 run for a short trial period. When ready,
start v3.6 with a metadata-only recording discovery slice for KP School Committee, using
fixtures and dry-run behavior before any media download or transcription.
