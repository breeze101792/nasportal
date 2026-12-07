# NAS Portal — design docs

Entry point for the design set. Read top to bottom for the icon-resolution
change; each row links the doc that owns the fact.

**Change under design:** app icons fail to appear for some apps, and never
recover in that browser. Scope is the icon resolution path only.

**Decision:** icons resolve entirely in the browser. No server-side fetch, no
proxy, no stored icon state on the server. An icon is shown only when *this
client* can load it; otherwise the letter glyph stays.

**Domain profile:** web (Flask + vanilla JS). **No hardware.**

| ID | Doc | Owns | Status |
| --- | --- | --- | --- |
| — | [requirements/requirements.md](requirements/requirements.md) | `REQ-ICON-*` numbered, testable | draft |
| — | [requirements/scope.md](requirements/scope.md) | must / should / out of scope, the MVP line | draft |
| — | [requirements/flows.md](requirements/flows.md) | use cases: trigger, happy path, branches, failure | draft |
| — | [requirements/features/icon-resolution.md](requirements/features/icon-resolution.md) | the resolution order and its edge cases | draft |
| — | [architecture/overview.md](architecture/overview.md) | components, boundaries, data flow, modularization decision | draft |
| `MOD-1002` | [architecture/modules/icon-resolver.md](architecture/modules/icon-resolver.md) | `frontend/js/api.js` icon contract | draft |
| — | [architecture/data-model.md](architecture/data-model.md) | browser store, TTLs, ownership | draft |
| `ADR-0001` | [architecture/decisions/ADR-0001-browser-side-icon-load.md](architecture/decisions/ADR-0001-browser-side-icon-load.md) | why there is no same-origin icon proxy | draft |
| `ADR-0002` | [architecture/decisions/ADR-0002-client-only-resolution.md](architecture/decisions/ADR-0002-client-only-resolution.md) | why `/api/favicon` is deleted and discovery is client-side | draft |
| `ADR-0003` | [architecture/decisions/ADR-0003-ttl-icon-cache.md](architecture/decisions/ADR-0003-ttl-icon-cache.md) | why the cache expires and the key changes | draft |
| `IF-1001`..`IF-1003` | [contracts/api.md](contracts/api.md) | `GET /api/favicon` removed; `POST /api/scrape` unchanged; store versioned | draft |
| — | [contracts/schemas.md](contracts/schemas.md) | browser store shape, retired server shape | draft |
| — | [testing/TEST_PLAN.md](testing/TEST_PLAN.md) | strategy, layout, what runs where | draft |
| `T-ICON-*` | [testing/cases.md](testing/cases.md) | test cases | draft |
| — | [testing/trace.md](testing/trace.md) | REQ → module → T matrix | draft |
| — | [operations/build.md](operations/build.md) | toolchain, commands | draft |
| — | [operations/deploy.md](operations/deploy.md) | run, upgrade, rollback | draft |
| `RISK-*` | [security/threat-model.md](security/threat-model.md) | the SSRF that is deleted, residual risk | draft |
| — | [research/favicon-probe.md](research/favicon-probe.md) | probe evidence that motivated the change | as-run |

## Optional folders not created

- `ui/` — no screen, layout, token, or component changes. Icons render through
  the existing `.card .icon` and `.app-row .icon` rules
  (`frontend/css/style.css:402,790`). A visual guideline would have nothing to
  rule on.
- `reference/` — existing behaviour is documented in `README.md` and
  `CLAUDE.md`; this change does not create a new subsystem.
- `hardware/` — no board, pinout, or power design.

## Open questions

| ID | Question | Effect |
| --- | --- | --- |
| Q-1 | Is the portal served over HTTPS while some apps are plain HTTP? | With this design those icons will not appear — mixed content is blocked in `<img>`. The rule makes that correct behaviour, not a bug. Raise it only if you want a proxy after all. |

## Decisions in one line each

1. The browser resolves the icon. The server is not involved.
2. The candidate list is derived from the app URL in the browser: the admin's
   icon, then `favicon.ico` in the app's directory, then `favicon.ico` at the
   origin root.
3. The icon is a reachability signal: if this client cannot load it, the letter
   glyph shows.
4. A failed load is remembered with a TTL, never permanently.
5. The service worker precache name is bumped, so an installed PWA stops running
   the old client after the next navigation.

## Known loss, accepted

Without a server-side page read the browser cannot discover
`<link rel="icon">`. It tries the conventional paths (`favicon.ico` in the app
directory, then `favicon.ico`/`.png`/`.svg`, `web/favicon.ico`,
`static/favicon.ico` at the origin), which covers Jellyfin, Plex and the common
self-hosted layouts. An app that serves its icon from anywhere else shows the
letter glyph unless the admin pastes the icon URL. This is the cost of the
client-only rule.
