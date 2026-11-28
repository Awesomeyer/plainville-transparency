# October 19 King Philip recording pilot review

November 25, 2026. The corrected software passed independent review for a fresh local generation at the existing meeting URL, `/meetings/1`.

## Findings and recheck

| Finding | Correction verified |
| --- | --- |
| A body and date match could attach full-committee audio to a same-day subcommittee page. The district scheduled both on October 19. | The snapshot must include the known official agenda-and-exhibits PDF for the 7 p.m. meeting. The validator also checks the official TelVue URL, media ID, title and duration. A same-day snapshot with a different packet fails before generation. |
| Valid whole-recording timestamps and a matching aggregate segment count could conceal a segment attributed to the wrong audio chunk. | The validator checks each chunk's own contiguous slice, ordering and bounds. The retained ASR can extend a segment end 1.484 seconds beyond a chunk boundary. The two-second allowance preserves those original estimates while requiring starts to fall within their own chunk, with one millisecond of rounding tolerance at the start. The final timestamp remains within the full audio. |

Independent execution of `tests.test_recording_pilot`, `tests.test_terra_runner` and `tests.test_local_document_run` passed all 38 tests. The fixture exercises failed generation, a reserve deferral and a successful same-URL recovery. Generation receives the document pages and all supplied transcript entries. The shared writer renders first and atomically replaces the meeting JSON. The previous snapshot, source metadata and transcript are retained in the run directory. The page displays the official recording URL and manual seek instructions. A second recording attempt cannot generate again, and the document runner preserves existing recording coverage if a new document arrives.

## Real recording evidence

The merged transcript exactly matches the ordered concatenation of all fourteen retained per-chunk ASR outputs, including all 2,412 segments and their original timestamps. The pilot sends whole-second citation locators to Terra and preserves the original precision in the saved transcript. The audio decode report accounts for 8,139.16 seconds against the player's 8,139-second duration. Detected speech starts at 92.24 seconds and ends at 8,085.198 seconds. The provider metadata and the current caption probe both list zero caption tracks.

Fresh machine transcriptions of 30-second windows beginning at 120, 4,000 and 8,030 seconds align with the retained transcript on the corresponding topics. Names differ in the opening roll call. These comparisons establish approximate alignment at those locations. Full speech recovery, individual names and vote results require separate evidence.

The historical October 20 transcription log starts at 19:10:48. The last parallel worker completed at 19:30:07, about 19 minutes 18 seconds later using the unrounded log times. This interval includes an interrupted attempt and overlapping workers. The scripts use local `small.en` on CPU with int8 computation. This pilot reuses that transcript. Historical wall time excludes the current Terra generation and does not measure CPU time, peak memory or an uninterrupted transcription run.

Local evidence includes `tmp/kp-transcription-tools/kp-2026-10-19/`, `tmp/phase2-audio-coverage.json`, `tmp/phase2-audio-spotcheck.json`, `tmp/phase2-caption-probe.json`, and the packet review in `tmp/kp-public-pilot-2026-10-19/source-checkpoint.md`.
