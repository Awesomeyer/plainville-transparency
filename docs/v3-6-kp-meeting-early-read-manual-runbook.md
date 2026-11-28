# v3.6 KP Meeting Early Read Manual Runbook

> Current-state note (2026-09-05): this remains the manual workflow for selected pilots.
> ADR 002 separately approves bounded automatic sampling for new, non-baseline KP TelVue
> videos in the sole user's private digest. Neither path permits public Early Reads.

Status: manual internal workflow

Date: 2026-07-07

## Purpose

Use selected King Philip School Committee recording slices to learn what happened before
official minutes are available.

This workflow is for internal triage/indexing only. It is not a full transcript workflow, not
official minutes, and not publication-ready.

## Evidence Behind This Workflow

- `faster-whisper` `tiny.en` is fast enough and useful for local internal triage when the
  slice contains speech.
- Silent/opening slices are not useful.
- Agenda-guided sampling produced denser useful signals than blind offsets.
- `tiny.en` can identify reports, themes, handbook/policy discussion, and possible
  action/vote regions, but it cannot be trusted for exact names, motions, vote outcomes, or
  official policy language without human review.
- The bottleneck is slice selection, not model size.

## 1. Inputs

Required:

- KP recording identity:
  - `provider_id`
  - meeting date
  - recording title/page URL
- Local recording artifact folder:
  - `artifacts/recordings/king-philip-school-committee/YYYY-MM-DD/`
- Agenda or meeting packet source:
  - imported `documents` row, packet URL, or local PDF
- Human-entered agenda item list when the packet is scanned, blank, or hard to parse.

Recommended human-entered agenda item list shape:

```text
1. Student report / student representative report
2. Superintendent or administrator report
3. Public comment
4. Action item / vote / consent item
5. Handbook / policy / budget / facilities discussion
6. Closing / future agenda
```

Optional:

- Rough recording offsets discovered from prior sampling.
- Notes from agenda packet page order.
- Later official minutes for verification after they arrive.

## 2. Slice Selection Method

Select 3-5 agenda-guided windows.

Rules:

- Prefer 60-120 second slices.
- Skip opening silence and roll-in time by default.
- Avoid recognition-heavy windows unless recognitions are the thing being checked.
- Prefer windows likely to contain:
  - reports,
  - action items,
  - votes/motions,
  - handbook or policy discussion,
  - public comment,
  - superintendent/admin updates,
  - post-secondary/career-readiness language,
  - budget/facilities issues.
- If no exact offsets are known, sample around likely meeting phases:
  - early after recognitions,
  - middle reports,
  - later action/policy items,
  - closing/future agenda only if relevant.

Minimum viable set:

- one report slice,
- one action/vote/policy slice,
- one later discussion or closing slice.

Mark each sampled slice as:

- `silent/low-signal`
- `ceremonial/recognition`
- `report/theme`
- `candidate action/vote`
- `public comment`
- `needs human review`

## 3. Transcription Method

Use only:

- `faster-whisper`
- model `tiny.en`
- local CPU/int8 mode

Do not use `base.en` or larger models unless a later explicit boundary approves it.

Each transcript must be saved locally beside the slice:

```text
segments/
  2100-2220.wav
  2100-2220.json
  2100-2220-tiny-en-transcript.json
  2100-2220-tiny-en-transcript.txt
```

Transcript output is raw machine text for internal review. Do not publish it.

## 4. Early Read Packet Structure

Write one local unpublished packet:

```text
artifacts/recordings/king-philip-school-committee/YYYY-MM-DD/early-read.md
```

Use this structure:

```text
# KP Meeting Early Read - YYYY-MM-DD

Status: local unpublished draft / human-reviewed
Source recording: provider_id ...
Coverage: sampled slices only, not full meeting
Transcript backend: faster-whisper tiny.en

## Source Limits

## Agenda / Packet Source

## Sampled Coverage

## What We Know Early

## Possible Action / Vote Candidates

## Public Comment / Policy / Budget Signals

## Personnel / Recognition / Ceremonial Notes

## Needs Human Review

## Did This Beat Manual Scrubbing?

## Recommendation
```

Each finding should include a recording timestamp and confidence where useful.

Good early-read language:

- "appears to"
- "candidate action item"
- "requires human review"
- "the transcript suggests"
- "confidence: medium for topic, low for exact wording"

Avoid:

- "approved"
- "voted unanimously"
- "officially decided"
- exact speaker names unless verified
- exact motion language unless verified

## 5. Human-Review Checklist

Before using an Early Read for any decision, check:

- Did the packet sample enough of the meeting to support the claim?
- Are possible action/vote items verified against the recording?
- Are motion language, mover/seconder, and vote outcome verified?
- Are names, acronyms, schools, and towns corrected?
- Are policy/handbook/budget claims tied to the agenda packet or later minutes?
- Are uncertain claims marked as uncertain?
- Is the packet clearly local, unpublished, and unofficial?
- Does the packet identify useful regions faster than manual video scrubbing?

Later, when official minutes arrive:

- Compare the Early Read against approved minutes.
- Note missed topics, false positives, and useful early warnings.
- Decide whether the next recording merits the same workflow.

## 6. Explicit Limits

This workflow is:

- unofficial,
- sampled,
- incomplete,
- internal only,
- unpublished,
- human-reviewed,
- not a substitute for official minutes.

Out of scope:

- full meeting transcription,
- automatic historical backfill,
- processing non-KP bodies,
- scheduler automation,
- email or digest inclusion,
- public transcript/summary publication,
- Gemini or paid/live transcription APIs,
- `base.en` or larger models without explicit approval,
- speaker diarization,
- DB `transcript_path` or `summary_path` publication updates.

## 7. Stop Conditions

Stop or park the lane when:

- selected slices are repeatedly silent or low-signal,
- agenda-guided windows do not identify useful topics faster than scrubbing,
- `tiny.en` output is too noisy for reliable internal triage,
- human review takes longer than manually watching the relevant recording portion,
- the recording mainly contains ceremonial material and no actionable civic signal,
- official minutes arrive quickly enough that Early Read adds little value.

## 8. Future Escalation Criteria

Consider one narrow escalation only after manual Early Read succeeds on multiple KP meetings.

Possible escalations:

- Human-entered agenda-item template for repeatable packet creation.
- A tiny helper command that records selected offsets and writes a packet shell.
- `base.en` test only if `tiny.en` captures the right slice but wording errors materially
  harm action/vote/policy facts.
- More slices only when the packet identifies a high-value topic requiring follow-up.

Do not automate the scheduler, process all recordings, or publish outputs until the manual
workflow consistently proves value.

## Recommendation

Ready for the next real KP meeting recording as a manual workflow.

The next implementation boundary should be a packet-shell helper or template only: a local
manual form where the user enters provider ID, agenda item labels, and candidate offsets, and
the output records sampled coverage and review status. Avoid broader automation until one or
two more KP meetings prove that agenda-guided Early Read reliably saves time.
