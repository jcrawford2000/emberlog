# Emberlog Web Roadmap

**Status:** Phases 0, 1 and 3 done. Decisions D1–D5 settled 2026-12-10.
**Date:** 2026-12-04 (updated 2026-12-10)
**Scope:** `packages/web`, plus the API and transcriber changes the web features depend on

Each numbered item below is one branch and one PR, following `DEVELOPMENT.md`.
Items that change an API endpoint, an event payload or the database also update the
matching canon doc (`API_CONTRACT`, `EVENT_MODEL`) in the same PR.

---

## Decisions (settled 2026-12-10)

| # | Decision | Blocks | Outcome |
|---|---|---|---|
| D1 | Where dispatch audio lives so the browser can play it | Phase 3 | **Postgres, via the API.** The transcriber cuts each dispatch out of its recording, encodes it as Opus (it already has ffmpeg) and uploads it to a new API endpoint; the API stores the bytes in its own table (not on `incidents`). Clips are kept **30 days**: each upload deletes older clips, so no scheduler is needed. Rejected: MinIO (a new service for ~1 GB/year) and the transcriber serving its own files (couples the browser to the GPU host, breaks `DEPLOYMENT_MODEL`). |
| D2 | Geocoding source for the map | Phase 4 | **The Maricopa County public geocoder**, behind a small interface so it can be swapped. It handles intersections, which dispatches use often. Sending addresses to it is fine: they are already broadcast over the air. |
| D3 | Map rendering | Phase 4 | **Leaflet with OpenStreetMap tiles** (a dark tile style to match the theme). |
| D4 | How a Special Call (or any later dispatch to the same address) finds its original dispatch | Phase 5 | **Matched in the API when the dispatch is stored**, saved as a nullable `parent_incident_id`. Every dispatch, special calls included, states the address. Widened 2026-12-18 from special calls only to any dispatch, so repeat calls to one address group too. The UI stays read-only: no manual linking or unlinking. Rule details in Phase 5. |
| D5 | Where ntfy notifications are sent from, and what triggers them | Phase 6 | **Self-hosted ntfy in the cluster; the API's outbox drain publishes to it directly.** Rules live in the API config map. Single recipient (Justin, Android) for now, so no iOS upstream is needed. The old notifier (Firebase users, sms/email/web channels, its tables and `notifier_base_url`) is not in use and is removed. Per-user profiles and notification settings in the web UI are a future roadmap. |

---

## Phase 0: Quick fixes (bugs found in review) — done

Shipped in #48–#53, with follow-ups #55 (cache headers) and #56 (stale decode sites).

1. **Traffic is empty after a page reload.** The API's `/traffic/summary` and
   `/traffic/live-calls` default to `instance_id=trunk-recorder`, but the live recorder
   reports as `dauntless`, so the snapshot comes back empty until live events trickle in.
   Fix: make the default come from config (or return all instances when none is given).
   Confirmed: both endpoints return data with `?instance_id=dauntless`.
2. **Light cards on the dark theme.** `--color-card: #FAFAFA` makes the KPI tiles and the
   Recent Calls panel white. This also hides the "Show" label next to the row-count
   dropdown and the "Clear filter" chip (white text on white). Move cards to the dark
   palette.
3. **MVC filter pill matches every 962.** The parser outputs `962` (plus qualifiers like
   "962 rollover", "962 involving pedestrian"), but `categories.ts` only knows phrases like
   "Traffic Collision". Map any incident type starting with `962` to MVC. *(Your item 4.)*
4. **Remove the internal file path** shown at the bottom of the incident detail.
5. **Cap or explain decode rates above 100%** (AZWINS-WT showed 102.5%).
6. **Remove unused dependencies and dead code:** FontAwesome, `framer-motion`,
   `src/types/emberlogTypes.ts`.

## Phase 1: Mobile Dispatch (highest impact) — done

Shipped in #57 (list/detail) and #58 (card redesign), with follow-ups #59 (touch scrolling)
and #60 (header, collapsible stats, phone card layout). Web 0.2.6.

7. **List / detail navigation on small screens.** Today the feed grows to about 29,000px
   and the detail panel sits below it, so tapping an incident appears to do nothing.
   - Below the `lg` breakpoint, show only the list. Tapping an incident opens its detail
     full screen at its own route (`/dispatch/:id`); Back returns to the same scroll
     position.
   - Desktop keeps the two-column layout, using the same route for the selected incident
     (so a selected incident can be linked to).
   - Compact the four KPI cards into one horizontally scrollable row on mobile.
   - Collapsible filter bar on mobile; keep the search box visible.
   - A "N new incidents" pill when new incidents arrive while you're scrolled down, instead
     of pushing the list under your thumb.
8. **Dispatch card redesign.** *(Your item 6.)*
   ```
   <Incident Type> <Special Call>      <Channel>      <Time>
   <Address>                                          <City>
   <Units>
   ```
   - Time stays relative ("3 min ago"); hovering (or long-pressing on mobile) shows the
     full timestamp.
   - The Special Call badge only appears on real special calls.
   - Incidents the parser couldn't read cleanly (for example a type of "Altered level of
     contact: 184-27 Oak Avenue" with no address) get a visible "unparsed" style instead of
     looking like normal data.
   - Built mobile-first, so it pairs with item 7.

## Phase 3: Working audio player *(D1)* — done

Shipped in #62 (table), #63 (API endpoints), #64 (transcriber upload) and the web player PR.

12. **API audio storage and endpoints.** Two PRs, per the API's rule that new tables
    ship separately:
    - 12a. Migration: an `incident_audio` table keyed by incident id.
    - 12b. Endpoints, added to `API_CONTRACT`. Upload: the transcriber sends the Opus clip
      for an incident; the API stores it as given. Playback:
      `GET /api/v1/incidents/{id}/audio`, with range requests so seeking works; 404 when
      the clip is missing or expired. Retention: each upload deletes clips older than 30
      days.
13. **Transcriber uploads the clip** after the incident is stored: the dispatch's own cut
    of the recording (or the whole recording when it holds one dispatch), encoded as Opus.
    A failed upload is retried and never blocks the incident itself. `source_audio` (the transcriber's local
    path) stays for debugging but is no longer shown anywhere.
14. **Real player in the incident detail:** play/pause, seek, playback position, and a real
    waveform computed from the audio in the browser. Replaces the current fake waveform
    and dead play button. Incidents older than 30 days show "Audio no longer available".

## Phase 4: Working map *(D2, D3)* — done

15. **Geocode incidents** in the API when they're stored, using the Maricopa County
    geocoder, including intersections ("27th Ave and Indian School"). Only the address is
    sent: crews often cross city lines, and adding the unit's city lost good matches. Save `lat`, `lon` and a
    `geocode_status` (ok / not found / error), all nullable. Backfill existing incidents
    with a one-off script.
16. **Map in the incident detail** (Leaflet, OSM tiles, dark style), with a pin at the
    incident location; show "Location not found" when geocoding failed. The tiles are
    OpenStreetMap's own, darkened in the browser: ready-made dark tiles (CARTO) now need an
    API key.
17. **Feed map**, before Phase 5: a List / Map switch on the Dispatch page.
    - Shows incidents dispatched in the last 30 minutes, one pin per address with a count.
      Another dispatch to the address restarts its 30 minutes. Phase 5 replaces the
      address match with real links; a special call linked after the pin expired brings the
      incident back for another 30 minutes.
    - Clicking a pin opens the incident: beside the map on desktop; on phones Back returns
      to the map.
    - Follows the feed's filters, except the time filter. Incidents without a location are
      counted and listed ("8 not on the map").
    - Fits all pins when opened and never moves by itself; a "Fit all" button refits. Pins
      fade with age, and the one being auto-played pulses.

### Auto-play — done

17a. **Auto-play new dispatches**, before Phase 5: a toggle on the Dispatch page plays
    dispatches as they arrive, one at a time.
    - Only those matching the feed's filters, except the time filter. Dispatches that waited
      more than 5 minutes in the queue, or arrived more than 15 minutes late, are skipped.
    - While it's on, a bar under the page title shows the incident type being played and how
      many are waiting, opens the incident and can skip.
    - Playing a clip by hand pauses auto-play and clears the queue. Restarting begins with
      the next new dispatch.
    - Off after every page load, because browsers block sound until the user taps. Stops
      when leaving the Dispatch page.

### Location recovery — in trial

17b. **Infer locations the geocoder couldn't find** (plan and measurements: draft PR 73).
    A locator worker on Tortuga lists real sound-alike addresses near the units and picks one
    only when it clearly stands out; fair matches must also be chosen by Qwen3.5 4B. Shown as
    a hollow "Likely location" pin. Runs in trial mode (logs only) until 50 fresh picks are
    confirmed by ear with at least 45 right; then live, then once over the last 30 days.

## Phase 5: Link Special Calls (and repeat dispatches) to the original dispatch *(D4)*

A Special Call always adds units to an existing incident, and always states its address.
Other dispatches to the same address soon after (a second 911 call, a re-dispatch) belong
to the same incident too.
*(Your item 5.)*

18. **Matching rule in the API**, run when any dispatch is stored: the most recent
    incident with the same normalized address dispatched within the previous **2 hours**,
    using the channel as a tiebreaker. The new dispatch links to that incident's parent if
    it has one, otherwise to the incident itself, so every link points at the first
    dispatch and links never nest. Most special calls come within 30 minutes; the 2-hour
    window covers major incidents. When nothing matches, leave it unlinked rather than
    guessing. Links are never edited by hand.
19. **Schema and events:** add nullable `parent_incident_id` to incidents, include it in
    `dispatch.incident.created`, and send `dispatch.incident.updated` for the parent so the
    UI can show the added units. Every incident also carries `linked_incident_ids` (derived,
    not stored), which is what changes in the parent's update. Update `EVENT_MODEL`.
20. **UI (read-only):** the special call card shows "Adds units to <type> at <address>" and
    links to the parent. The parent's detail lists its special calls and the combined unit
    list. Option: nest special calls under their parent in the feed.

## Phase 6: Notifications with ntfy *(D5)*

*(Your item 3.)*

21. **Run ntfy in the cluster** (its own k8s manifests, reachable from the API and from
    Justin's Android phone), with an access token stored as a k8s secret.
22. **Remove the old notifier:** the drain's posts to `notifier_base_url`, the
    `app/notifier` client code, its settings, and its user / channel / notification tables
    (dropped by a new migration).
23. **ntfy publisher** in the API's outbox drain: posts title, body, priority, tags and a
    click link to the incident's `/dispatch/:id` page.
24. **Notification rules** in the API config map: which incidents notify which topic (by
    category, city, unit, incident type, special call), plus priority mapping (for example
    working fires as high priority). One recipient for now.
25. *(Future roadmap)* User profiles with notification settings managed from the web UI.

## Phase 7: Encryption indicator on Traffic

*(Your item 7.)*

The data mostly exists already. Each live call from trunk-recorder carries an `encrypted`
flag, the API passes it through, and the Recent Calls table shows an "ENC" badge per call.
What's missing is talkgroup-level knowledge ("this channel is always encrypted").

26. **Track encryption per talkgroup** in the API: record the last-seen encrypted state per
    talkgroup (and optionally import trunk-recorder's talkgroup CSV, where mode `E` / `DE`
    marks encrypted talkgroups).
27. **UI:** a lock icon next to encrypted talkgroups in Recent Calls, an option to hide
    encrypted traffic (the API already supports `hide_encrypted`), and an encrypted count
    per system on the health cards.

## Phase 8: Traffic and shared polish

28. **Mobile Traffic:** on small screens, show each call as a stacked row (time, talkgroup,
    live/duration) instead of the 7-column table that scrolls sideways.
29. **Traffic history:** load recent ended calls on page open, not only ones seen since the
    page loaded.
30. **Shared UI pieces in `core/ui/`:** connection status pill, empty state, error boundary.
    Both pages use them instead of their own copies.
31. **Lighter system cards:** the three large decode-rate rings take a lot of space for one
    number each.
32. **Switch frontend tests to Vitest**, as `WEB_ARCHITECTURE` recommends.

## Phase 2: Dispatch data foundations (moved to the end, low priority)

9. **Filters in the URL** (`?q=&cat=&city=...`), as `WEB_ARCHITECTURE` requires. Filtered
   views can be bookmarked and survive reloads.
10. **Load older incidents.** The feed loads only the latest 200. Add "load more" /
    infinite scroll using the existing paged `GET /api/v1/incidents`, so time filters
    cover more than 200 rows.
11. **Keep the selected incident** when filters change instead of silently jumping to the
    first incident.

---

## Out of scope here (tracked elsewhere)

- Parser misreads such as "Altered level of contact: 184-27 Oak Avenue" belong to the
  transcriber pipeline and its eval process, not the web roadmap.

## Suggested order

1. ~~Phase 0 (quick fixes)~~ done
2. ~~Phase 1 (mobile Dispatch + card redesign)~~ done
3. Phases 3–7; all decisions are settled and each phase is independent
4. Phase 8 (polish)
5. Phase 2 (Dispatch data foundations), low priority
