# Complete King Philip recording pilot

November 25, 2026. Greg approved the real Phase 1 page and explicitly deferred narrow-screen visual QA so the recording pilot can proceed. The implementation follows the approved project specification, using the same local meeting page and simple file artifacts.

## Inputs and approach

Use the October 19, 2026 King Philip full committee recording, TelVue media 1052669, with the existing 42-page agenda and exhibits. The retained source metadata records no caption tracks. Reuse the completed local `small.en` transcription as the fallback input. Its fourteen audio chunks cover 8,139.16 seconds. Revalidate the saved transcript's completeness, source identity, segment bounds, ordered timestamps, and chunk timeline before use.

The transcript has machine-recognition errors and unreliable speaker names. Its speech segments begin about 92 seconds into the recording and end about 54 seconds before the audio ends. These speech boundaries do not establish missing audio. Report the difference between processed audio coverage and recovered speech.

## Implementation tasks

1. Add a small recording-pilot command for the existing local meeting directory and a selected meeting ID. It reads saved transcript and source metadata, validates their association, and retains them with a copy of the previous snapshot.
2. Extend the shared Terra generation path with optional recording input. Supply every timestamped transcript segment plus retained document context, then generate with Terra low under the approved allowance reserve. Ask for recording-based updates first and packet context afterward, with clear dates and distinctions between discussion, proposals, and decisions.
3. Atomically update the same meeting snapshot with the generated text, document sources, recording source, and processing coverage. Preserve the prior page if input validation, generation, or storage fails. Keep source documents, raw responses, and basic run metrics.
4. Add focused tests for incomplete or mismatched transcript inputs, failed update and recovery, mixed document/recording citations, and legacy document behavior. Run the real pilot when the allowance permits it and retain elapsed time and rounded allowance observations.

## Citation and acceptance evidence

Document citations use their actual PDF page numbers. Video citation labels display “Video timestamp” and a recording-relative time. Use the official player URL with visible manual seek instructions unless timed-link behavior has actually been established. Avoid invented query parameters.

Inspect representative beginning, middle, and ending passages and their time alignment using retained audio and transcript evidence. Identify transcription uncertainty, distinguish October 5 draft-minute votes from October 19 actions, and check selected budget/MCAS passages against the existing packet and reviewed source checkpoints. This assesses the pilot and does not introduce a routine editorial publication gate.

The output is a fresh local recording-based meeting page at the existing URL, with a retained prior version and a run record. Greg reviews the result before advancing. Scheduling, operational email, public deployment, and other boards remain in later phases.
