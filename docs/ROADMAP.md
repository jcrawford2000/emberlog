# Emberlog Web Roadmap

**Status:** Draft, nothing built yet
**Date:** 2026-12-04
**Scope:** `packages/web`, plus the API and transcriber changes the web features depend on

Each numbered item below is one branch and one PR, following `DEVELOPMENT.md`.
Items that change an API endpoint, an event payload or the database also update the
matching canon doc (`API_CONTRACT`, `EVENT_MODEL`) in the same PR.

---

## Decisions needed before building

| # | Decision | Blocks | Options / recommendation |
|---|---|---|---|
| D1 | Where dispatch audio lives so the browser can play it | Phase 3 | The transcriber's audio is on its own disk (`/mnt/data/emberlog/inbox/...`). `DEPLOYMENT_MODEL` forbids shared filesystems. **Recommended:** the transcriber uploads the clip to object storage (MinIO / S3) and the incident stores a key; the API serves it through `GET /api/v1/incidents/{id}/audio`. Alternative: the transcriber serves its own files over HTTP (simpler, but couples the browser to the GPU host). |
| D2 | Geocoding source for the map | Phase 4 | **Recommended:** self-hosted Photon or Nominatim with Arizona OSM data (free, private, no rate limits). Alternatives: Maricopa County's public geocoder, or a paid service (Mapbox / Google). Geocode once in the API when the incident is stored, save `lat`/`lon` on the incident. |
| D3 | Map rendering | Phase 4 | **Recommended:** MapLibre GL or Leaflet with OSM tiles (or self-hosted tiles). |
| D4 | How a Special Call finds its original dispatch | Phase 5 | See Phase 5. Needs a `parent_incident_id` on incidents and a change to the `dispatch.incident.*` payloads. |
| D5 | Where ntfy notifications are sent from, and what triggers them | Phase 6 | The API already has an outbox "drain" that posts new incidents to an external notifier service (`notifier_base_url`, not in this repo, built around Firebase users and sms/email/web channels). **Recommended:** replace that target with a direct ntfy publisher in the drain, with rules in config (topics, plus filters by city / category / unit / special call). Decide whether the old notifier service and its user/channel tables are retired. |

---

## Phase 0: Quick fixes (bugs found in review)

Small, independent PRs. Can start immediately.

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

## Phase 1: Mobile Dispatch (highest impact)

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

## Phase 2: Dispatch data foundations

9. **Filters in the URL** (`?q=&cat=&city=...`), as `WEB_ARCHITECTURE` requires. Filtered
   views can be bookmarked and survive reloads.
10. **Load older incidents.** The feed loads only the latest 200. Add "load more" /
    infinite scroll using the existing paged `GET /api/v1/incidents`, so time filters
    cover more than 200 rows.
11. **Keep the selected incident** when filters change instead of silently jumping to the
    first incident.

## Phase 3: Working audio player *(blocked on D1)*

12. **Transcriber stores the clip** in the location chosen in D1 and records a reference on
    the incident.
13. **API audio endpoint** (`GET /api/v1/incidents/{id}/audio`, with range requests so
    seeking works). Added to `API_CONTRACT`.
14. **Real player in the incident detail:** play/pause, seek, playback position, and a real
    waveform (computed from the audio in the browser, or generated by the transcriber).
    Replaces the current fake waveform and dead play button.

## Phase 4: Working map *(blocked on D2, D3)*

15. **Geocode incidents** when they're stored; save `lat`/`lon` (nullable). Backfill
    existing incidents with a one-off script.
16. **Map in the incident detail**, with a pin at the incident location; show "location not
    found" when geocoding fails.
17. *(Later, optional)* A map view of all incidents currently in the feed.

## Phase 5: Link Special Calls to the original dispatch *(needs D4)*

A Special Call always adds units to an existing incident. *(Your item 5.)*

18. **Matching rule in the API**, run when a special call is stored. Proposed: the most
    recent non-special incident with the same normalized address within a time window
    (for example 2 hours), using the channel as a tiebreaker. When nothing matches, leave
    it unlinked rather than guessing.
19. **Schema and events:** add `parent_incident_id` to incidents, include it in
    `dispatch.incident.created`, and send `dispatch.incident.updated` for the parent so the
    UI can show the added units. Update `EVENT_MODEL`.
20. **UI:** the special call card shows "Adds units to <type> at <address>" and links to
    the parent. The parent's detail lists its special calls and the combined unit list.
    Option: nest special calls under their parent in the feed.

## Phase 6: Notifications with ntfy *(needs D5)*

*(Your item 3.)*

21. **ntfy publisher** in the API's outbox drain: posts title, body, priority, tags and a
    click link to the incident's `/dispatch/:id` page. Configured with the ntfy server URL,
    topics and an access token stored as a k8s secret.
22. **Notification rules** in config: which incidents notify which topic (by category,
    city, unit, incident type, special call), plus priority mapping (for example working
    fires as high priority).
23. *(Later)* Manage rules from the web UI instead of config.

## Phase 7: Encryption indicator on Traffic

*(Your item 7.)*

The data mostly exists already. Each live call from trunk-recorder carries an `encrypted`
flag, the API passes it through, and the Recent Calls table shows an "ENC" badge per call.
What's missing is talkgroup-level knowledge ("this channel is always encrypted").

24. **Track encryption per talkgroup** in the API: record the last-seen encrypted state per
    talkgroup (and optionally import trunk-recorder's talkgroup CSV, where mode `E` / `DE`
    marks encrypted talkgroups).
25. **UI:** a lock icon next to encrypted talkgroups in Recent Calls, an option to hide
    encrypted traffic (the API already supports `hide_encrypted`), and an encrypted count
    per system on the health cards.

## Phase 8: Traffic and shared polish

26. **Mobile Traffic:** on small screens, show each call as a stacked row (time, talkgroup,
    live/duration) instead of the 7-column table that scrolls sideways.
27. **Traffic history:** load recent ended calls on page open, not only ones seen since the
    page loaded.
28. **Shared UI pieces in `core/ui/`:** connection status pill, empty state, error boundary.
    Both pages use them instead of their own copies.
29. **Lighter system cards:** the three large decode-rate rings take a lot of space for one
    number each.
30. **Switch frontend tests to Vitest**, as `WEB_ARCHITECTURE` recommends.

---

## Out of scope here (tracked elsewhere)

- Parser misreads such as "Altered level of contact: 184-27 Oak Avenue" belong to the
  transcriber pipeline and its eval process, not the web roadmap.

## Suggested order

1. Phase 0 (quick fixes), in parallel with settling decisions D1–D5
2. Phase 1 (mobile Dispatch + card redesign)
3. Phase 2 (Dispatch data foundations)
4. Phases 3–7 in whatever order the decisions are settled; each is independent
5. Phase 8 (polish)
