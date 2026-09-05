# ADR 002: v3.6 Video Transcript and Early Read Boundary

Status: accepted for design and manual pilot work

Date: 2026-07-13

## Context

Plainville Transparency can discover meeting videos, but official minutes may arrive
weeks or months later. A recording can provide useful early signals, yet full automatic
transcription would add media access, compute, quality, privacy, and operational costs.

The project already has a v3.5 daily monitoring loop and a v3.6 recording queue. The
recording lane must remain subordinate to the civic information goal: help a person find
important moments sooner, without presenting unofficial output as minutes.

## Decision

Adopt a narrow, manual-first KP Meeting Early Read lane.

- Reuse `meeting_videos` for recording identity and `meeting_recordings` for lightweight
  queue state.
- Keep media, raw transcripts, reviewed transcripts, and Early Reads in ignored local
  artifact directories; do not put large content in SQLite.
- Prefer provider captions when available.
- When captions are unavailable, sample selected audio slices before considering a full
  recording transcription.
- Use a backend-agnostic interface in the design, with local `faster-whisper` as the
  current pilot backend.
- Label output as sampled, unofficial, incomplete, and human-reviewed or awaiting review.
- Keep Early Reads out of the public site, routine digest, alerts, and daily scheduler
  until a separate approval gate is passed.
- Do not expand beyond KP until repeated pilots show that the workflow saves time and
  produces useful, reviewable signals.

## Consequences

The first useful outcome is a timestamped internal aid for deciding what to inspect in a
recording. It will not produce complete minutes, reliable speaker attribution, or
automatic coverage of every meeting.

The user must explicitly select a recording and approve any live media access or paid
transcription work. A future change to scheduler, email, public publishing, or additional
bodies requires a new design boundary.

## Rejected Alternatives

### Automatic full transcription of every discovered video

Rejected because it would create unbounded media, compute, and review work before value is
proven.

### Add transcripts directly to the v3.5 digest

Rejected because unofficial, incomplete claims should not appear alongside document
summaries and official records without review.

### Start with all monitored boards

Rejected because source matching, recording availability, and review quality are not yet
known outside KP.

### Store transcript bodies in SQLite

Rejected because SQLite should hold operational state and identifiers, not large artifact
content.

## Approval Gates

The following require explicit approval before implementation or execution:

1. Downloading media for a selected recording.
2. Calling a paid or live transcription service.
3. Processing a full meeting rather than short samples.
4. Including Early Reads in email or the public site.
5. Adding recording processing to the scheduler.
6. Expanding from KP to another body.
