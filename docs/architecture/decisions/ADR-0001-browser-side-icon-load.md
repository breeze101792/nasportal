# ADR-0001 — The icon is loaded by the browser, never proxied

Status: accepted · Date: 2026-12-05

## Decision

The browser loads the icon directly from the app host with `<img>`. No
same-origin `/api/icon` byte proxy, now or as a follow-up.

## Why

A proxy was evaluated and rejected on three grounds, each verified in this
codebase:

1. **It breaks per-visitor resolution.** The client resolves the app URL for
   the caller, and translated apps receive a synthesized host from `_swap_host`
   (`backend/services/networks.py:438,563`) that is not present in `apps.json`.
   A proxy scoped to "configured app URLs" would reject exactly those apps.
2. **The NAS is the wrong vantage point.** The resolver exists because the
   visitor and the NAS may reach different URLs (`kind: other_network`,
   `public_ip`; `backend/routes/apps.py:244-258`). A server-side fetch
   reintroduces the limitation that removing server-side auto-fill fixed
   (`backend/routes/apps.py:299-306`).
3. **Same-origin SVG is stored XSS.** `image/svg+xml` is inert in `<img>` but
   executes on top-level navigation, and the portal sets no CSP
   (`backend/app.py:38-47`). Proxying it hands an app script the portal origin.

A fourth reason now applies, and it is the product rule: the icon states that
*this client* can reach the app. Only the browser can make that statement.

## Consequences

- The icon is always truthful about the viewer's network position.
- Mixed content (HTTPS portal, HTTP app) and untrusted certificates mean no
  icon. That is the rule, not a defect (`REQ-ICON-N1`).
- No endpoint returns bytes, so no exfiltration path and no origin-XSS
  primitive. `security/threat-model.md`.
- The server cannot discover icon paths for the client, so non-conventional icon
  URLs need the admin to set them (`ADR-0002`).

## Alternatives rejected

| Alternative | Why not |
| --- | --- |
| Proxy all icons same-origin | the four grounds above |
| Proxy only when the app scheme is blocked by the page scheme | inherits ground 2, needs SSRF hardening plus a byte cache, and contradicts the reachability rule |
| Server-side icon cache to reduce fetches | the browser is already the cache; adds invalidation with no user-visible effect |
