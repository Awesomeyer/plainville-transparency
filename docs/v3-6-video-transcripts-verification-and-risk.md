# v3.6 Video Transcript and Early Read Verification/Risk Plan

> Current-state note (2026-09-05): manual-pilot controls below still apply to manual work.
> ADR 002 separately approves bounded automatic sampling for new, non-baseline KP TelVue
> videos in the private digest. Public publication, full meetings, other bodies, and paid or
> live transcription services remain outside the boundary.

Date: 2026-07-13

## Verification Claims

Each implementation slice should state which claims it proves:

1. Recording identity matches an existing `meeting_videos` row.
2. Provider metadata and artifact paths are recorded with provenance.
3. No media or transcript work occurs in dry-run or queue-only mode.
4. Any sampled transcript is tied to an explicit time range.
5. Early Read language distinguishes observation, inference, and uncertainty.
6. Human review status is visible.
7. Behavior outside the approved private Early Read path is unchanged.

## Required Evidence for a Manual Pilot

- Source page and provider ID.
- Meeting date and body match.
- Caption probe result, including absence of captions when applicable.
- Artifact manifest listing what was requested, downloaded, extracted, or transcribed.
- Backend name and version/configuration.
- Slice offsets and runtime.
- Raw transcript retained locally when transcription occurs.
- Reviewed Early Read with timestamps and uncertainty notes.
- Comparison to later minutes or direct recording review when available.

## Risk Controls

### Cost and resource use

Keep local pilot slices short and one-recording scoped. Do not call paid APIs or process a
full meeting without explicit approval and a cost/runtime estimate.

### Accuracy

Do not state exact motions, vote counts, names, legal conclusions, or executive-session
details as fact unless verified against the recording or official documents. Use candidate
language and timestamps.

### Provenance

Do not store expiring playback URLs as permanent public links. Preserve provider ID, source
page, retrieval time, and artifact manifest.

### Privacy and publication

Keep raw transcripts and Early Reads in ignored local artifacts. Manual-pilot material must
not enter email. Only the bounded ADR 002 path may add qualified Early Read notes to the
private digest. No Early Read material may enter the public site or shared repository.

### Operational safety

Keep manual transcription outside the daily scheduler. The bounded ADR 002 path may run in
the existing scheduler, but failure must preserve ordinary video-link delivery and must not
prevent source checks, summaries, alerts, or digest delivery.

### Scope creep

Default to no historical backfill, no multi-body processing, no speaker diarization, no
automatic full transcription, and no public publishing.

## Verification Artifact Format

Each pilot should produce a short `docs/verification-v3-6-*.md` file containing the date
and selected recording, commands run, files created, media/transcription boundaries,
quality and time observations, test and Ruff results if code changed, and a decision to
continue, revise, or park.
