# v3.6 Video Transcript Phase Handoff

> Superseded handoff (2026-09-05). Phase 3 is complete, and ADR 002 now approves the bounded
> automatic private digest path. Do not use the task below as current implementation scope.

Paste the following into a new session after reviewing the referenced files.

```text
Read first:
C:\Users\wehme\Dev\AGENTS.md
C:\Users\wehme\Dev\Developer-Vault\VAULT-INDEX.md
C:\Users\wehme\Dev\Developer-Vault\10-projects\civic-transparency-v3\AI-CONTEXT.md
C:\Users\wehme\Dev\plainville-transparency-v3\docs\v3-6-recording-transcription-design.md
C:\Users\wehme\Dev\plainville-transparency-v3\docs\adr-002-v3-6-video-transcripts.md
C:\Users\wehme\Dev\plainville-transparency-v3\docs\v3-6-video-transcripts-implementation-plan.md
C:\Users\wehme\Dev\plainville-transparency-v3\docs\v3-6-video-transcripts-verification-and-risk.md

Work in:
C:\Users\wehme\Dev\plainville-transparency-v3

Goal:
Begin v3.6 Phase 3: a manual, local Early Read packet-shell helper for one selected KP
School Committee recording.

Do:
- inspect the current meeting_videos/meeting_recordings schema and recordings commands
- implement only the Phase 3 packet-shell slice in the implementation plan
- keep the helper fixture-testable and dry-run safe
- add focused tests
- run the full tests, Ruff, and pipeline.status --json
- create a repo-local verification artifact

Do not:
- process all historical recordings
- download media automatically
- call Gemini or a paid/live transcription API
- send email or alerts
- change scheduler behavior
- publish transcript or Early Read content
- expand beyond King Philip School Committee
- modify the Windows Scheduled Task
- commit to Git unless separately requested

Stop and report if implementation would require any approval-gated action in ADR 002.

Expected output:
1. What changed
2. Commands run and results
3. Verification artifact path
4. Evidence that v3.5 behavior is unchanged
5. Any new approval needed for the next phase
```
