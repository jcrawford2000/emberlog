# Location Recovery: Plan

**Status:** Proposed. Nothing here is built except the test tools in `packages/eval/locations/`.

## Goal

About one in five dispatches with an address isn't on the map, because the county geocoder
doesn't recognise what speech recognition wrote down ("Isart Road" for Dysart Road). Recover
the ones we can be confident about, shortly after the dispatch arrives, and mark them as
inferred.

A wrong pin is worse than no pin. When in doubt, the dispatch stays off the map.

## What the tests showed

150 random failed dispatches were located by ear. 105 could be placed; 45 couldn't be made out.

| Setup | Right | Wrong | Picked, but not verifiable |
|---|---|---|---|
| Rules alone | 52 | 2 | 6 |
| **Rules, model confirms doubtful matches** | **51** | **1** | **4** |
| Rules, then the model picks from the rest | 60 | 8 | 13 |
| Model alone | 48 | 9 | 11 |

- That recovers about a third of failures, taking located dispatches from about 79% to 86%.
- The rules were tuned on these 150, so expect somewhat worse on new dispatches. With the
  true street deliberately hidden, the rules picked a false address for 25 of 200; the model
  turned down 11 of those. Step 6 measures it on fresh dispatches before anything goes live.
- Model: **Qwen3.5 4B** through Ollama. It takes 0.4 s and fits on Tortuga's graphics card
  beside whisper. Qwen3 8B made more mistakes and didn't fully fit. This was measured while
  the radio was quiet, not under heavy load.

## How it works

1. A dispatch is stored as today. The API tries the geocoder, and may answer `not_found`.
2. A small worker on Tortuga, the **locator**, hears about it on the existing event stream.
3. It lists real addresses that sound alike near the dispatched units, using Census streets,
   station locations, and where each unit has worked before.
4. Rules pick one only if it clearly stands out. If the sound match is only fair, the model
   must choose the same one, or there is no pick.
5. The worker sends the location to the API, which saves it and tells open pages.

The dispatch itself is never delayed; only the pin arrives a few seconds later. If the
locator, Ollama or the geocoder is down, everything else behaves as it does today. After a
restart, the locator goes back over the last 2 hours through `GET /api/v1/incidents`.

## Changes that need approval

### Database (migration 1.6.0, its own PR)

- `geocode_status` gains the value `inferred`. `lat`/`lon` are then set, as for `ok`.
- New nullable column `inferred_address`, set only when the status is `inferred`.
- `address` is never changed: it stays what was heard.

### API: `PUT /api/v1/incidents/{id}/location`

```json
{ "address": "1110 N Dysart Rd", "lat": 33.46, "lon": -112.34 }
```

- `200` with the incident. Repeating the call is safe.
- `404` unknown incident; `409` when the status is `ok`, so an inferred location can never
  replace a real one; `422` for coordinates outside the region.
- Only the locator may call it. How writes to the API are authenticated needs a decision
  before step 3.

### Event: `dispatch.incident.updated`

Sent after a location is saved. **The canon and the web app disagree on its payload:**
`EVENT_MODEL` suggests `{id, changes}`, while the web app already handles this event by reading
a full incident. Proposal: carry the full incident, exactly like `dispatch.incident.created`,
and update `EVENT_MODEL`. Clients then need only one way to read incidents. Phase 5 uses the
same event.

### New module: `packages/modules/locator`

- Runs on Tortuga as a user service next to the transcriber, with its own environment.
- The matching code moves there from `packages/eval/locations/`; the test tools then import it,
  so what is measured is what runs.
- Model instructions and `stations.json` go in `regions/phoenix-regional`, and `AGENTS.md`'s
  file list is updated. Street data (about 20 MB, rebuilt from Census files) and unit areas
  (from our own history) are built on Tortuga and stay out of git.

### Web

- The incident's map shows an inferred pin in a different style, labelled
  "Likely location: 1110 N Dysart Rd", with the address as heard still in the heading.
- An update must not count as a new dispatch for auto-play or the "new incidents" pill.

## Steps

Each is one PR, in this order.

1. This plan and the test tools.
2. Migration 1.6.0. *(Justin applies it.)*
3. API endpoint, event, and contract updates.
4. Web: inferred pins. Before the locator, so no page meets a status it doesn't know.
5. The locator, in **trial mode**: it logs its picks and sends nothing.
6. After a few days, confirm 50 fresh picks by ear. Switch it on if at least 45 are right;
   otherwise tighten the rules and repeat.
7. Run it once over the last 30 days.

The feed map (roadmap item 17) doesn't depend on this and shows inferred pins once both exist.

## Left out for now

- House numbers with missing digits (about 7 of the 38 addresses the list missed): better
  fixed in transcription, through the eval process.
- Dispatches whose units couldn't be read (6 of 38), for the same reason.
- Existing pins far from their units. One of 200 checked looks wrong (44 km away).
- Station and street data refresh: by hand, when Phoenix Fire or the Census publishes updates.
