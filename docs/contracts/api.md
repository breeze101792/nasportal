# API contracts

## IF-1001 — `GET /api/favicon` — removed

Deleted by `ADR-0002`. The route no longer exists; `GET /api/favicon` returns
`404`.

No replacement endpoint. The browser resolves icons itself; it makes no request
to the portal for them (`REQ-ICON-024`, `REQ-ICON-027`).

The ID is retired, not reused. The withdrawn shape (`?url=` → `{favicon}`, then
the never-shipped `?app=` → `{favicons}`) is recorded in
`architecture/decisions/ADR-0002-client-only-resolution.md` for anyone reading
old branches.

## IF-1002 — `POST /api/scrape` (unchanged)

```
POST /api/scrape          login required
body: {"url": "<free text>"}
200:  {"title": str, "description": str, "favicon": str, "url": str}
```

Unchanged in this change: same route, same body, same four keys, same scraper
(`backend/routes/apps.py:492`, `backend/services/scraper.py`). The add form uses
`title`, `description` and `url`; it never reads `favicon` and never prefills the
icon field (`tests/test_api.py:381-393`). `favicon` keeps its best-effort value
so the contract does not change.

Its existing SSRF exposure is pre-existing, login-gated, and out of scope
(`security/threat-model.md` `RISK-0002`).

## IF-1003 — `nasportal.favicons.v2` (browser store)

Not HTTP. Versioned because it outlives a page load. Shape:
`contracts/schemas.md` `S-3`. Read failures degrade to a cache miss; write
failures are ignored. It holds URLs, never image bytes, and is never sent to the
server.

## Consumed, unchanged

| Endpoint | Fields this change depends on |
| --- | --- |
| `GET /api/apps` (`apps.py:263`) | each app carries `id`, resolved `url`, `icon`, and `probe_urls` |
| `GET /api/apps/resolved` (`apps.py:543`) | same, filtered per visitor |

`probe_urls` is new and response-only: an ordered list of every URL the app
declares — the resolved pick first, then the stored `urls`, then the legacy
`url` (which the resolver ignores once structured `urls` exist). The browser
probes each one for an icon, because only it knows which is reachable. It is
not written to `apps.json` and the edit form never sees it.

The resolved `url` is the probe base, so the icon matches the link it sits on.
`_resolve_apps` (`backend/routes/apps.py:217-259`) is not modified.
