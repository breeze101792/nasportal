# Threat model

Scope: the icon resolution path. Session handling, auth, and storage are
unchanged and were checked sound by review.

## Removed by this change

### RISK-0001 — unauthenticated SSRF through `GET /api/favicon` (was: high) — fixed

Before: the endpoint is public, accepts any `http(s)` URL, and calls the
scraper, which issues `requests.get(url, allow_redirects=True)` and reads the
whole body (`backend/routes/apps.py:521-540`,
`backend/services/scraper.py:28-29`). Any guest could make the NAS fetch
`127.0.0.1:2375`, `169.254.169.254`, or any host the NAS reaches but the guest
does not, and use success vs. 12 s timeout as a reachability and timing oracle.
The endpoint's docstring claimed the surface equalled the browser's — it did not,
because the request originated from the NAS.

Fixed by deletion (`ADR-0002`). The route no longer exists
(`REQ-ICON-027`), so there is no server-side fetch to steer, no redirect pivot,
and no body read. This is a reduction in attack surface, not a rework.

### RISK-0007 — unbounded page fetch — fixed

The deleted path loaded an arbitrary body into memory (`scraper.py:29`). It is
gone with the route. `scraper.py` keeps the same behaviour for `POST /api/scrape`
(`RISK-0002`).

## Residual, accepted

| ID | Risk | Why accepted | Cheapest mitigation if it matters |
| --- | --- | --- | --- |
| `RISK-0002` | `POST /api/scrape` is still a URL fetch with `allow_redirects=True` and a full body read. Login-gated (`backend/routes/apps.py:492`). | Pre-existing; not in this change's path. Only an authenticated admin can reach it, and it returns page metadata, not bytes. | add the same redirect/body bounds to `scrape()` |
| `RISK-0003` | App URLs are admin-set through one shared password; `GET /api/apps` is public, so internal `host:port` values are enumerable. | Pre-existing. The icon path now only makes the *browser* talk to those hosts, which is what the admin's link already does. | login rate limiting; reject userinfo in stored app URLs |
| `RISK-0004` | Portal pages send no CSP (`backend/app.py:38-47`). | No new same-origin content is served: icons load cross-origin in `<img>`, where SVG is inert. No proxy exists to serve app bytes from the portal origin (`ADR-0001`). | add `Content-Security-Policy` via `after_request` |
| `RISK-0005` | Dependencies are pinned by lower bound only (`requirements.txt`). | Unchanged by this design. | lockfile |
| `RISK-0006` | The browser store (`localStorage`) is readable by any script on the portal origin. | It holds icon URLs already visible in the DOM, not secrets. Deleting the endpoint removes the one path that could have served attacker-controlled content from this origin. | none needed |

## Rejected design, recorded

A same-origin `GET /api/icon` byte proxy was rejected. It would have:

- required an IP-range block that breaks LAN apps, or accepted an open fetch;
- streamed bytes from the NAS (an exfiltration path the deleted endpoint did not
  have — that one returned URLs only);
- served attacker-influenced `image/svg+xml` from the portal origin → stored XSS
  on top-level navigation, with no CSP to stop it.

`ADR-0001`.

## Checked, unchanged

| Control | Finding |
| --- | --- |
| session cookie flags (`backend/app.py:50-56`) | `HttpOnly`, `SameSite=Lax`, `Secure` opt-in — sound |
| `login_required` on mutations (`backend/routes/apps.py:284,326,…`) | present |
| atomic JSON writes (`backend/storage.py:33-91`) | unchanged |
| frontend URL escaping (`safeUrl`, `cssEsc`, `frontend/js/api.js:68-76`) | unchanged; `safeUrl` still gates link targets |
| new image sources | candidates are derived from an admin-set app URL, not from user input |
