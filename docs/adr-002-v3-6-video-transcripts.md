# ADR 002: v3.6 Video Transcript and Early Read Boundary

Status: amended; private digest automation approved

Date: 2026-07-13

Amended: 2026-09-05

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

### 2026-09-05 amendment

The sole user and digest recipient accepted the June 15 pilot as useful without a separate
human review step. New, non-baseline KP TelVue videos may now receive an automatic private
Early Read during the existing daily digest run. The implementation:

- samples six two-minute windows across the recording;
- uses only locally cached `faster-whisper tiny.en` on CPU;
- saves ignored local artifacts and reuses them after an email failure;
- labels the result sampled, unofficial, and incomplete;
- directs the reader to meeting materials for exact details;
- sends the ordinary video link when Early Read generation fails;
- does not process historical baseline videos, non-KP bodies, or full meetings;
- does not publish Early Reads on the public site.

The private email exposes only four provenance fields (body, meeting date, title, source)
and a four-column table (timestamp, agenda label, notes, confidence in notes).

This amendment approves the media sampling, local transcription, scheduler execution, and
private email inclusion needed for that bounded path.

The amendment supersedes the earlier blanket restriction on routine digest and scheduler
use only for this exact private path. The public-site restriction remains in force.

## Consequences

The first useful outcome is a timestamped internal aid for deciding what to inspect in a
recording. It will not produce complete minutes, reliable speaker attribution, or
automatic coverage of every meeting.

Manual pilots still require explicit recording selection and approval for live media work.
The bounded automatic private path above does not require per-recording selection. Paid or
live transcription services, full-meeting processing, public publishing, and additional
bodies require a new design boundary.

## Rejected Alternatives

### Automatic full transcription of every discovered video

Rejected because it would create unbounded media, compute, and review work before value is
proven.

### Add transcripts directly to the v3.5 digest (original decision)

Originally rejected before the June 15 pilot. The 2026-09-05 amendment later approved only
sampled, qualified Early Read notes for the sole recipient's private digest; it did not
approve full transcripts or public output.

### Start with all monitored boards

Rejected because source matching, recording availability, and review quality are not yet
known outside KP.

### Store transcript bodies in SQLite

Rejected because SQLite should hold operational state and identifiers, not large artifact
content.

## Approval Gates

Outside the exact automatic private path approved by the amendment, the following require
explicit approval before implementation or execution:

1. Downloading media for a selected recording.
2. Calling a paid or live transcription service.
3. Processing a full meeting rather than short samples.
4. Including Early Reads in any additional email surface or the public site.
5. Adding any other recording processing to the scheduler.
6. Expanding from KP to another body.
