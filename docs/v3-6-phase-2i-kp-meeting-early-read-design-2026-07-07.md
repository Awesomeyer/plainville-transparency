# v3.6 Phase 2I KP Meeting Early Read Design Checkpoint

Date: 2026-07-07

## Product Reframe

The v3.6 product goal is not full transcription. The goal is to know what happened at King
Philip School Committee meetings before official minutes are available.

Evidence from Phases 2F-2H:

- Full transcription is not the product.
- `faster-whisper` `tiny.en` is good enough for local internal triage when the slice contains
  speech.
- Silent/opening slices are not useful.
- Ceremonial and thematic content can be identified.
- Formal vote/action extraction has not yet been proven.
- The limiting factor is finding useful parts of the recording, not yet model capacity.

Recommendation: continue v3.6 as a narrow **KP Meeting Early Read** lane.

## 1. Early-Read Artifact

A KP Meeting Early Read artifact should be short, source-linked, timestamped, and explicitly
human-reviewed. It should not look like official minutes or a polished public summary.

Recommended shape:

```text
# KP Meeting Early Read - YYYY-MM-DD

Status: local draft / human-reviewed
Source recording: provider_id ...
Coverage: sampled slices only, not full meeting
Transcript backend: faster-whisper tiny.en

## What We Know Early

- [timestamp] Topic or event observed
- [timestamp] Report/discussion/vote/public comment candidate
- [timestamp] Follow-up item or uncertainty

## Possible Action Items / Votes

- [timestamp] Candidate action item, with confidence
- [timestamp] Candidate vote/motion, with confidence

## Public Comment / Policy / Budget Signals

- [timestamp] Theme or issue

## Personnel / Recognition / Ceremonial Notes

- [timestamp] Recognition/proclamation/staff note

## Needs Human Review

- Unclear names
- Unclear motions/votes
- Slice gaps
- Items to verify against later minutes

## Source Limits

This early read is based on selected transcript slices only. It is not official minutes and
should not be published without human review.
```

## 2. What Can Be Learned Before Minutes Arrive

Recordings can provide early visibility into:

- Whether the meeting happened and roughly what kinds of items were discussed.
- Recognition/proclamation content and local actors involved.
- Student-support, staffing, school-program, policy, budget, or facilities themes.
- Possible public comment topics.
- Candidate motions, votes, reports, and follow-up items when sampled slices hit those
  moments.
- Timestamps for where a human should inspect the recording.

Recordings should not be treated as final authority for:

- Exact motion language.
- Vote counts.
- Legal/executive-session details.
- Speaker identity.
- Proper names that the model may mishear.
- Anything intended for publication.

## 3. Sampling Priority

Do not sample the opening first by default. The Phase 2F opening slice was mostly non-speech.

Recommended first sampling order:

1. Agenda/report/action windows, if discoverable from rough recording timing or agenda packet.
2. Superintendent report and administrator reports.
3. Public comment, if the meeting structure makes it locatable.
4. Vote/action windows near item transitions.
5. Closing section, only if action items or future agenda notes are likely.
6. Ceremonial/opening content, only as a fallback or when recognitions are themselves useful.

Opening silence, roll-in time, and generic ceremony should be skipped unless the user
specifically wants recognition coverage.

## 4. Minimum Slice Strategy For One Recording

Smallest useful manual strategy:

- Extract three short slices from provider_id `1026491` or a newly approved KP recording:
  - one early-post-opening slice,
  - one middle slice,
  - one later slice.
- Each slice should be 60-120 seconds.
- Run `tiny.en` only.
- Mark each slice as one of:
  - `silent/low-signal`,
  - `ceremonial/recognition`,
  - `theme/report`,
  - `candidate action/vote`,
  - `public comment`,
  - `needs human review`.
- Produce an early-read note only when at least one slice contains useful civic signal.

This is not full-meeting transcription. It is targeted sampling to decide whether the
recording deserves deeper review.

## 5. Manual / Human-Reviewed Work

Keep these manual for now:

- Choosing the next recording.
- Choosing candidate slice offsets.
- Deciding whether a transcript contains formal action content.
- Correcting names such as Wrentham and speaker names.
- Verifying possible motions, votes, public comment, or policy items.
- Deciding whether a recording deserves more slices.
- Comparing early-read claims against later official minutes.

The model can assist with rough text and timestamps, but a human should own civic claims.

## 6. Out Of Scope

Still out of scope:

- Full meeting transcription.
- Automated historical backfill.
- Processing other recordings or bodies.
- Larger models such as `base.en` until `tiny.en` fails on a known speech/action slice.
- Gemini or paid/live transcription APIs.
- Email, digest inclusion, or public publication.
- Scheduler behavior.
- DB `transcript_path` or `summary_path` publication fields.
- Speaker diarization or official speaker labels.
- Treating machine output as minutes.

## 7. Next Implementation Slice

Recommended next implementation slice: **manual Early Read packet for one KP recording**.

Keep it small:

1. Use provider_id `1026491` only.
2. Add no broad pipeline infrastructure.
3. Pick three manual candidate offsets that intentionally avoid the silent opening and
   recognition-heavy windows already tested.
4. Extract 60-120 second slices.
5. Run `tiny.en` only.
6. Write one unpublished `early-read.md` artifact with:
   - sampled coverage,
   - timestamped findings,
   - confidence/uncertainty,
   - whether any action/vote/report/public-comment signal was found,
   - recommendation whether the recording merits deeper review.

Success criterion for continuing: the early-read packet reliably points a human to meaningful
parts of the recording faster than manually scrubbing the video.

If it does not, park transcription and keep only metadata plus recording links until official
minutes or draft minutes arrive.
