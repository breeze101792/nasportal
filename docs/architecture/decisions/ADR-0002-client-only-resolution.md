# ADR-0002 — Icons resolve entirely in the browser; `/api/favicon` is deleted

Status: accepted · Date: 2026-12-05 · Supersedes the withdrawn server-side
lookup design (retired requirements `REQ-ICON-006`..`013`, `019`..`022`)

## Decision

1. `GET /api/favicon` is removed. Nothing replaces it.
2. The browser derives its own candidate list: stored `a.icon`, then
   `favicon.ico` in the app's directory, then `/favicon.ico` at the app's origin.
3. The icon is shown only when the browser can load one of those URLs.

## Why

- **Only the client knows what it can reach.** The portal is used from the LAN,
  from a VPN, and from outside. The same app resolves to a different URL for each
  viewer (`backend/routes/apps.py:244-258`). A server-side fetch answers a
  different question than the one the icon is supposed to answer.
- **The endpoint was an unauthenticated SSRF.** It accepted any `http(s)` URL and
  made the NAS fetch it with redirects followed and the whole body read
  (`backend/routes/apps.py:521-540`, `backend/services/scraper.py:28-29`). Any
  guest could make the NAS probe loopback, `169.254.169.254`, and other segments,
  and time the response. Deleting the route removes the surface; no rework is
  needed.
- **It bought less than it cost.** The scraper's own probe showed 14 of 72 hosts
  refusing the scraper but many still serving the icon to a browser. The server
  read was never authoritative.

## Consequence you accepted

The browser cannot read `<link rel="icon">`: a cross-origin `fetch` of the app's
HTML is blocked by CORS, and self-hosted apps do not send
`Access-Control-Allow-Origin`. So discovery is impossible client-side.

What remains is the convention set, per URL: the app's own `favicon.ico`, then
`favicon.ico`, `favicon.png`, `favicon.svg`, `web/favicon.ico` and
`static/favicon.ico` at the origin — which covers Jellyfin, Plex and the
common self-hosted layouts. An app that serves its icon from somewhere else
still shows the letter glyph unless the admin pastes the icon URL. That is the
price of the client-only rule.

## What it costs

| Item | Effect |
| --- | --- |
| `backend/services/scraper.py` | untouched; `POST /api/scrape` keeps working for the add form |
| `backend/routes/apps.py` | one route and its docstring deleted |
| SSRF surface | gone with the route |
| Per-app coverage | lower for non-conventional icon paths; manual icon is the escape hatch |

## Alternatives rejected

| Alternative | Why not |
| --- | --- |
| Keep `?app=<id>` and return candidates | still answers the NAS's reachability, not the client's; keeps an endpoint for no benefit |
| Client fetches the page with `mode: "no-cors"` | opaque response; the body cannot be read |
| Probe a list of known per-app icon paths | a hard-coded app catalogue, and it rots |
| Ask the client to resolve via CORS | self-hosted apps do not send the header, and adding it is out of our control |
