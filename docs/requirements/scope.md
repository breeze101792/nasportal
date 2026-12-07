# Scope

## Must have

- `REQ-ICON-001`..`005` — stored icon, fallback, first-load-wins.
- `REQ-ICON-024`..`029` — client-only resolution, candidate derivation, the
  reachability rule, the endpoint deleted.
- `REQ-ICON-014`..`018` — TTL cache, invalidation, upgrade safety, dedupe.
- `REQ-ICON-023` — the service worker precache name is bumped, so an installed
  PWA does not run the old client for one load.

## Should have

- A `console.warn` when a stored icon fails, naming the app id and the icon URL.
  Debug aid only, no UI.
- A short note in the add form's Icon field hint telling the admin the URL to
  paste for an app whose icon is not at `favicon.ico` (Jellyfin, Plex). Text
  only; no new control.

## Out of scope

| Item | Why |
| --- | --- |
| `GET /api/favicon` and all server-side icon lookup | Deleted, not reworked (`ADR-0002`). |
| Same-origin icon byte proxy | Breaks per-visitor resolution, adds a public byte-exfil path and an origin-XSS primitive (`ADR-0001`). |
| `<link rel="icon">` discovery | Impossible in the browser without CORS on the app (`REQ-ICON-N2`). |
| Icons for mixed-content or untrusted-certificate apps | The rule says the client decides; it cannot load them (`REQ-ICON-N1`). |
| Icon upload / icon picking UI | Not asked for. The admin can paste an icon URL or a `data:image/` URI. |
| Server-side auto-fill of `apps.json.icon` | The server never writes the icon; the admin owns it (`backend/routes/apps.py:299-306`, `tests/test_api.py:381-393`). |
| `POST /api/scrape` | Untouched. The add form keeps using it for title, description and URL. |
| Unpinned dependency versions (`requirements.txt`) | Tracked in `security/threat-model.md` as `RISK-0005`. |

## MVP line

`REQ-ICON-001`..`005`, `024`..`027`, `014`..`018`, `023`. That is the whole
change.

## Accepted loss

The browser cannot read the app's HTML, so it cannot discover where the icon is
declared. It tries two conventional paths. Apps that serve their icon elsewhere
need a manual icon URL. The reasoning is in `ADR-0002` and the loss is listed in
`docs/README.md`.

## Cost estimate

Client and route work only:

- `frontend/js/api.js` — rewrite `resolveApp` (icon + click target) and the cache (one file).
- `backend/routes/apps.py` — delete ~20 lines.
- `frontend/sw.js` — bump the precache name.
- Tests.

No new module, no new endpoint, no backend service change.
