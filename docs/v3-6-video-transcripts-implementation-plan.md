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
- The v3.5 scheduler may discover videos, but must not run transcription work.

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

### Phase 4: Repeated manual validation

Use the packet workflow on two or three fresh KP recordings. Compare the Early Read to later
minutes or direct recording review. Measure time saved, useful signals, missed items, false
or overconfident claims, review time, and local runtime. Stop if the packet does not save
time or reviewers cannot distinguish evidence from speculation.

### Phase 5: Explicit product decision

Only after Phase 4 decide whether to keep the lane manual-only, add a user-triggered full
transcript command, add a reviewed Early Read to the private digest, expand to another
body, or add scheduled processing. Each option requires its own approval and verification
artifact.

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
