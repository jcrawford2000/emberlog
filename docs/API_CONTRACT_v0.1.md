# Emberlog API Contract

**Version:** 0.1\
**Status:** Foundational Transport & Integration Contract\
**Applies To:** emberlog-api (Hub), modules, and emberlog-web

------------------------------------------------------------------------

## 1. Purpose

This document defines the transport and integration rules for the
Emberlog platform.

It specifies:

-   REST API conventions
-   SSE (Server-Sent Events) conventions
-   Module ingest interface
-   Event consistency guarantees

All Emberlog components MUST conform to this contract.

------------------------------------------------------------------------

## 2. Core Principles

1.  The hub is the single source of truth.
2.  All published data conforms to the canonical Event Model.
3.  REST and SSE use identical event envelopes.
4.  No module writes directly to platform storage.
5.  Backward compatibility is preserved once 1.0 is declared.

------------------------------------------------------------------------

# 3. REST API Conventions

All REST responses returning event data MUST use the canonical event
envelope defined in EVENT_MODEL.md.

## 3.1 Base Versioning

The API is versioned at the path level:

    /api/v1/

Breaking API changes require a new version path (e.g., `/api/v2/`).

------------------------------------------------------------------------

## 3.2 Event Query Endpoints

### GET /api/v1/events

Returns canonical events with filtering options.

Query parameters may include:

-   `domain` (traffic, system, dispatch)
-   `event_type`
-   `system`
-   `from` (ISO timestamp)
-   `to` (ISO timestamp)
-   `limit`
-   `offset`

Response:

``` json
{
  "data": [ { event_envelope }, ... ],
  "pagination": {
    "limit": 50,
    "offset": 0,
    "total": 1234
  }
}
```

------------------------------------------------------------------------

## 3.3 Domain-Specific Endpoints

The hub MAY provide optimized domain views for convenience.

Examples:

-   `GET /api/v1/traffic/calls`
-   `GET /api/v1/system/sites`
-   `GET /api/v1/incidents` (current dispatch incident projection)
-   `GET /api/v1/dispatch/incidents` (reserved canonical domain path)

These endpoints MUST still return canonical event envelopes or clearly
documented domain projections derived from them.

Domain projections MUST NOT invent incompatible schemas.

The current dispatch incident projection returns persisted incident rows derived from
`dispatch.incident.created` payloads. New live clients MUST consume dispatch updates
through the canonical `GET /api/v1/sse` stream with `domain=dispatch`, or
`event_type=dispatch.incident.created` and `event_type=dispatch.incident.updated`. Legacy raw incident streams are deprecated
and MUST NOT be used by new clients.

Each incident carries its location, looked up from its address when it is stored:

-   `geocode_status`: `ok`, `inferred` (see below), `not_found` (no match the API trusts),
    `error` (the geocoder was unreachable) or `null` (never looked up, e.g. no address).
-   `lat`, `lon`: WGS 84 degrees, set only when `geocode_status` is `ok` or `inferred`,
    otherwise `null`.
-   `inferred_address`: set only when `geocode_status` is `inferred`, otherwise `null`.

### Linked dispatches

When a dispatch is stored, the API links it to the incident it adds to (a Special Call,
a second call to the same house). Links are set only by the API, never edited by hand.

-   `parent_incident_id`: the incident this dispatch adds to, or `null` when it starts its
    own. It is the most recent incident with the same normalized address dispatched up to
    `INCIDENT_LINK_WINDOW_MINUTES` (default 120) before it, with the channel as tiebreaker;
    when that incident is itself linked, its parent is used instead. A parent never has a
    parent of its own, so links never nest. Nothing matching leaves it `null`.
-   `linked_incident_ids`: ids of the dispatches linked to this incident, oldest first;
    `[]` when there are none.
-   Storing a linked dispatch publishes `dispatch.incident.created` for it, then
    `dispatch.incident.updated` for its parent (whose `linked_incident_ids` grew).

### Inferred locations

When the geocoder can't place an address, the locator module may infer the real address
that was meant (for example "Isart Rd" heard for "Dysart Rd"). `address` always stays
what was heard; the inferred one is in `inferred_address`.

`PUT /api/v1/incidents/{id}/location` (used by the locator module)

-   Body: `{"address": "1110 N Dysart Rd", "lat": 33.4612, "lon": -112.3415}`.
-   Sets `geocode_status` to `inferred`, replacing any earlier inferred location, so
    retries are safe. Never replaces a location the geocoder found.
-   Publishes `dispatch.incident.updated` with the whole incident.
-   `200` with the incident. `404` unknown incident, `409` when `geocode_status` is `ok`,
    `422` invalid body or coordinates outside `LOCATION_BOUNDS`.

### Dispatch audio clips

Each incident MAY have one audio clip: the dispatch's own cut of the recording, encoded
as Opus in an Ogg container. Clips are binary media, not events, and are kept for a
limited time (`INCIDENT_AUDIO_RETENTION_DAYS`, default 30).

`PUT /api/v1/incidents/{id}/audio` (used by the transcriber module)

-   Body: the raw clip bytes, `Content-Type: audio/ogg`.
-   Stores the clip, replacing any earlier one for the incident, so retries are safe.
-   Also deletes clips older than the retention period.
-   `201` with `{incident_id, content_type, byte_size, created_at}`.
-   `400` empty body, `404` unknown incident, `413` larger than
    `INCIDENT_AUDIO_MAX_BYTES` (default 2,000,000), `415` any other content type.

`GET /api/v1/incidents/{id}/audio`

-   `200` with the clip (`audio/ogg`), `Accept-Ranges: bytes`.
-   A single `Range: bytes=…` request returns `206` with `Content-Range`, so players
    can seek; an unsatisfiable range returns `416`.
-   `404` when the incident has no clip or its clip has expired.

Errors from these endpoints use the error structure in section 6. The `PUT` endpoints need
the write key (section 7).

------------------------------------------------------------------------

# 4. SSE (Server-Sent Events) Conventions

SSE provides live event streaming.

## 4.1 Base Endpoint

    GET /api/v1/sse

Query parameters:

-   `domain`
-   `event_type` (repeatable; OR match when provided multiple times)
-   `system`

If no filter is provided, all events may be streamed.
When multiple filter categories are provided (`domain`, `event_type`, `system`), they are combined with AND semantics.

------------------------------------------------------------------------

## 4.2 SSE Event Format

Each SSE message MUST contain:

    event: <event_type>
    data: <JSON canonical event envelope>

Example:

    event: traffic.call.started
    data: { ...canonical envelope... }

Transport format MUST NOT diverge from REST envelope format.

------------------------------------------------------------------------

## 4.3 Reconnection Behavior

Clients:

-   MUST handle reconnect automatically.
-   MUST deduplicate using `event_id`.
-   SHOULD use `Last-Event-ID` when supported.

The platform does NOT guarantee replay unless explicitly implemented
later.

------------------------------------------------------------------------

# 5. Module Ingest Interface

Modules integrate with the hub via an ingest API.

## 5.1 Ingest Endpoint

    POST /api/v1/ingest/events

Payload:

``` json
{
  "events": [ { canonical_event_envelope }, ... ]
}
```

Rules:

-   Each event MUST validate against EVENT_MODEL.
-   Invalid events MUST be rejected with validation errors.
-   Partial success MAY be supported but must be clearly reported.

------------------------------------------------------------------------

## 5.2 Idempotency

The hub MUST treat `event_id` as idempotent.

Duplicate `event_id` submissions MUST NOT create duplicate stored
events.

------------------------------------------------------------------------

# 6. Error Handling

All API errors MUST use consistent JSON structure:

``` json
{
  "error": {
    "code": "string",
    "message": "string",
    "details": {}
  }
}
```

Validation errors SHOULD clearly indicate schema violations.

------------------------------------------------------------------------

# 7. Authentication

Reads (`GET`, including the SSE stream) are open: the web app reads from anywhere.

Every request that changes data (`POST`, `PUT`) MUST carry the write key:

``` http
X-API-Key: <API_WRITE_KEY>
```

-   Modules that write (the transcriber, the locator) hold the key in their own
    configuration. Browsers never do.
-   `401` (`unauthorized`) when the header is missing or wrong.
-   `503` (`writes_disabled`) when the API has no key configured: it refuses writes
    rather than accepting them from anyone.

Future versions MAY introduce:

-   Per-module keys
-   Role-based access for command endpoints
-   Audit logging

These will not alter canonical event schemas.

------------------------------------------------------------------------

# 8. Backward Compatibility Policy

Pre-1.0:

-   Breaking changes are allowed but discouraged.
-   Contracts should stabilize before 1.0.

Post-1.0:

-   Event envelope changes require major version bumps.
-   Deprecated fields MUST be supported for at least one minor version
    cycle.

------------------------------------------------------------------------

# 9. Design Guardrails

-   REST and SSE must remain symmetrical.
-   Transport format must remain thin; business logic belongs in modules
    or hub core.
-   Domain projections must be derived from canonical events.
-   The hub enforces structure, not interpretation.

------------------------------------------------------------------------

# End of API Contract v0.1
