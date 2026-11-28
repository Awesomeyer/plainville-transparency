# Automatic publication design

Status: **November 18, 2026: local replay and fresh Terra runner implemented; public publication disabled.**

Implementation checkpoint: Greg authorized a bounded local prototype, now described in the
[local runbook](direct-publication-local-runbook.md). Saved-response generation-to-display
is implemented. The [Terra runner](terra-runner-local-runbook.md) also generates from saved
PDFs using ChatGPT-signed-in Codex, records allowance observations, and publishes locally
without an editorial gate. Live automatic publication remains disabled. This does not reopen any of
the deferred mechanisms below.

## Goal and flow

Publish generated meeting summaries automatically, without routine human approval or a
separate factual verification/pass-fail decision before publication.

The intended flow is:

1. Obtain the meeting materials through the project's source-processing path.
2. Generate the meeting summary.
3. Publish the generated summary automatically at the meeting's stable URL.

Successful generation leads directly to publication. There is no intermediate checked,
verified, qualified or human-approved editorial state in this proposed automatic path.
Do not substitute a whole-summary quality assessment for the deferred claim-level checks.

## Deferred functionality

These are outside the current design and are not prerequisites for automatic publication:

- Independent factual verification, confidence scoring or a publication pass/fail gate,
  whether applied to individual claims or the entire summary.
- Claim-support decisions, dependency filtering, selective withholding and headline/overview
  re-verification based on rejected claims.
- Automatic material-error suppression, withdrawal, quarantine, restoration or a human
  resolution workflow for restoring affected coverage.
- Shadow qualification, claim-by-claim acceptance review and the earlier trial's case matrix
  as conditions that must pass before summaries can publish.

The existing Stage 1 decision engine and its demos remain saved, inactive reference work.
They are not the foundation or acceptance criteria for the simpler publication path.
Exception-email work from that prototype also remains deferred; it has not been reopened.

## Presentation

Keep one meeting URL. Per Greg's subsequent browser feedback, automatic summaries begin
directly beneath the meeting title: omit the duplicate header Agenda link, section heading
and generated-from introduction. Preserve the official agenda link below. Label video links
"Video timestamp: [time]" and place document links before video links. Retain source links,
generation/update dates, an AI-generated
label and the distinction from official minutes. Describe known source/processing gaps
when available. These inform readers; they do not establish factual verification or block
publication pending an editorial decision.

The generator should aim for an accurate summary. Its output is published without a
separate verifier certifying that accuracy. Do not describe generated summaries as verified.

## Implementation boundary

Ordinary software protections such as safe HTML rendering, valid storage writes and
keeping public HTTP read-only remain part of the implementation. They must not be used
to reintroduce deferred editorial verification or pass/fail requirements.

If generation does not produce a summary, there is no new summary to publish. This is a
processing failure, not an editorial rejection. Operational retry behavior can be specified
when the simpler path is implemented; this design adds no scheduler or notification system.

The current code still requires human-gated publication; this document does not change it.
Implement an explicit automatic publication path rather than inventing human approvals.
Live source/model/media processing, database migration, email delivery, deployment and
enabling publication require separately authorized work.

## Authority and next action

This direction supersedes the November 17 verification/claim-filter/suppression policy and
the earlier November 18 note deferring automatic publication itself. Automatic publication
is the goal; the deferred mechanisms above are excluded from the current scope.

Next: review the saved local example, then separately scope live integration. The local
prototype's authorization does not authorize live activation.
