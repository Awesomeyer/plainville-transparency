# KP Video Source Discovery - 2026-05-21

Scope: read-only source discovery for King Philip School Committee meeting videos. No scraper, digest, alert, summarization, deployment, or public-site behavior was changed.

## Findings

- The old Castus cloud object links tested today return `404 Not Found`:
  - `https://cloud.castus.tv/vod/cable8/private/67db1360f2ea1ce5123199a3?page=HOME`
  - `https://cloud.castus.tv/vod/cable8/private/677d4798e8f62462621d826e`
- The old direct Cable 8 storage URL still responds when the exact MP4 path is known:
  - `http://71.184.243.40/store-4/8911-KP-School-Committee-Meeting-v2/vod.mp4`
  - Status: `200`
  - Content type: `video/mp4`
  - Content length: `3701990112`
  - Last modified: `Tue, 28 Nov 2023 15:51:08 GMT`
- Directory browsing on the storage host is blocked:
  - `http://71.184.243.40/store-4/8911-KP-School-Committee-Meeting-v2/` returns `403`
  - `http://71.184.243.40/store-4/` returns `403`
- The current Wrentham Cable 8 KP page is public and now embeds Dacast, not Castus:
  - Page: `https://wrenthamcable8.com/kp-school-committee`
  - Embedded playlist iframe: `https://iframe.dacast.com/playlist/e394ef04-ce46-333e-91d6-df499606453a/f0e875c7-3fef-da46-a98c-a9aa981b51a7`
  - Playlist title: `KP School Committee Meetings`
- Dacast metadata can be read from the public playback API:
  - Playlist info endpoint:
    - `https://playback.dacast.com/content/info?contentId=e394ef04-ce46-333e-91d6-df499606453a-playlist-f0e875c7-3fef-da46-a98c-a9aa981b51a7&provider=universe`
  - Individual VOD info endpoint pattern:
    - `https://playback.dacast.com/content/info?contentId={contentId}&provider=universe`
  - Individual VOD access endpoint pattern:
    - `https://playback.dacast.com/content/access?contentId={contentId}&provider=universe`
- For the sample video `KP School Committee - March 23, 2026`, the access endpoint returned an HLS `.m3u8` URL. The manifest fetch succeeded with:
  - Status: `200`
  - Content type: `application/x-mpegURL`
  - Variant observed: `1920x1080`, `BANDWIDTH=6603000`, `CLOSED-CAPTIONS=NONE`

## Current Playlist Inventory

The Dacast playlist reported 21 KP School Committee items:

1. `KP School Committee - March 23, 2026`
2. `KP School Committee March 9, 2026`
3. `KP School Committee February 25, 2026`
4. `KP School Committee Meeting - February 9, 2026`
5. `KP School Committee January 12, 2026`
6. `KP School Committee Meeting - December 15, 2025`
7. `KP School Committee - December 1, 2025`
8. `KP School Committee Meeting - November 3, 2025`
9. `KP School Committee - October 15, 2025`
10. `KP School Committee - September 22, 2025`
11. `KP School Committee - September 8, 2025`
12. `KP School Committee Meeting - June 9, 2025.mp4`
13. `KP School Committee Meeting - April 28th, 2025`
14. `KP School Committee Meeting-January 27th, 2025`
15. `KP School Committee Meeting - February 24th, 2025`
16. `KP School Committee Meeting - May 12, 2025`
17. `KP School Committee Meeting - March 17th, 2025`
18. `KP School Committee Meeting - March 3rd, 2025`
19. `KP School Committee Meeting - March 3rd, 2025`
20. `KP School Committee Meeting - April 7th, 2025`
21. `KP School Committee Meeting - February 24th, 2025`

## Interpretation

The best current discovery source is the Wrentham Cable 8 KP page and its Dacast playlist, not the old Castus cloud links. Exact historical MP4 paths on the old storage host can still work, but the host does not expose browsable indexes, so it is not a good primary discovery mechanism.

For a future implementation, a read-only KP video source checker could:

1. Fetch the Wrentham Cable 8 KP page.
2. Extract the Dacast playlist iframe.
3. Query Dacast `content/info` for the playlist.
4. Normalize the returned VOD titles into meeting dates.
5. Optionally query `content/access` for a selected VOD only when transcription or media validation is needed.

No captions were found in the sample Dacast metadata (`subtitles: []`), and the sample HLS manifest advertised `CLOSED-CAPTIONS=NONE`.
