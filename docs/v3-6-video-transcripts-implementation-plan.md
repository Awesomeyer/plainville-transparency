# v3.6 Video Transcripts and Early Reads: Implementation Plan

Date: 2026-07-13

## Success Condition

For selected KP recordings, a person can identify useful meeting moments faster than by
manually scrubbing the full video, while every claim remains traceable to a recording
timestamp and clearly marked as unofficial.

The success condition is not merely that a transcript exists. It must improve timely civic
understanding without creating an unreliable second minutes system.

## Current Baseline

- `pipeline.kp_videos` and `pipeline.northtv_videos` discover video metadata.
- `meeting_videos` is the source of recording identity.
- `pipeline.recordings` provides a KP metadata queue and controlled pilot-artifact flow.
- Local recording artifacts are ignored by Git.
- The existing daily scheduler may create a bounded automatic Early Read for a newly
  discovered, non-baseline KP TelVue video before sending the private digest.

## Phases

### Phase 1: Metadata and queue

Complete. Create lightweight recording rows from existing video rows, avoid historical
backfill by default, and expose read-only queue inspection.

### Phase 2: One-recording feasibility pilot

Substantially complete; preserve as a manual pilot boundary. For one selected KP TelVue
recording, inspect captions, record provenance, prepare local metadata, extract short audio
slices when explicitly approved, and test local transcription on speech-bearing slices.

No full meeting download, public output, digest inclusion, scheduler work, or automatic
historical processing belongs here.

### Phase 3: Repeatable Early Read packet

This is the next implementation slice. Add only a local packet-shell helper or template
that records:

- provider ID and meeting date;
- agenda sections or labels selected for review;
- slice start/end offsets;
- transcript artifact paths and backend metadata;
- candidate observations with timestamps;
- confidence and human-review status;
- unresolved names, votes, and action items.

The helper should be fixture-testable and safe to run without media access. Any command
that fetches media must remain explicit and single-recording scoped.

### Phase 4: Initial manual validation

The June 15 pilot was accepted as useful for early orientation. Exact details remain in the
meeting materials, so a separate human review gate is not required for the sole recipient's
private digest.

### Phase 5: Private digest decision

Approved on 2026-09-05: automatically generate a sampled Early Read for new KP TelVue videos
inside the existing daily pipeline and include it in the sole user's private digest. Keep
full transcripts, historical backfill, other bodies, and public-site publication outside
this boundary.

## Files Likely to Change for Phase 3

- `pipeline/recordings.py` or a small adjacent helper module;
- focused `tests/test_recordings.py` additions;
- `README.md` command documentation;
- a new manual packet template or ignored artifact example;
- a `docs/verification-v3-6-early-read-packet-*.md` artifact.

Do not change `pipeline/scheduler.py`, digest selection, alert behavior, public routes, or
the Windows Scheduled Task for Phase 3.

## Verification Commands

```powershell
uv run python -m unittest discover -s tests
uv run ruff check .
uv run python -m pipeline.status --json
```

Also verify that the new helper does not call the network in dry-run/template mode, invoke
Gemini or a transcription API, send email, alter scheduler behavior, publish artifacts, or
select all historical recordings by default.

## Stop Conditions

Stop and reassess if implementation requires scheduler changes, automatic media backfill,
speaker diarization, public publishing, or a second body before the KP pilot is evaluated.
