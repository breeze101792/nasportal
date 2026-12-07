# Requirements — icon resolution

Each requirement is individually testable. "Icon" means the image shown on a
portal card (`frontend/js/portal.js:163-165`) or an `/app` row
(`frontend/js/apps.js:158-160`). "Letter glyph" is the `.icon-fallback` div that
shows the title's initial.

## Resolution order

| ID | Requirement | Acceptance criterion |
| --- | --- | --- |
| `REQ-ICON-001` | A stored `a.icon` is used when it loads. | With `a.icon` set to a reachable image, the DOM contains `img.icon` with that `src`. |
| `REQ-ICON-002` | A stored `a.icon` that fails to load falls through to the derived candidates instead of stopping at the letter glyph. | With `a.icon` set to a 404, the app's `favicon.ico` is probed and, if it loads, rendered. |
| `REQ-ICON-003` | `a.icon` is only bypassed when it fails. A loading stored icon is never replaced. | After a re-render, `img.icon.src` is still `a.icon`. |
| `REQ-ICON-004` | The client keeps the first candidate whose `<img>` `load` event fires, in list order. | Candidates `[A, B]`, `A` 404s and `B` loads → `img.icon.src` ends as `B`. |
| `REQ-ICON-005` | When no candidate loads, the letter glyph remains and no unhandled rejection is logged. | With every candidate 404ing, `.icon-fallback` is visible. |

## Client-only resolution

| ID | Requirement | Acceptance criterion |
| --- | --- | --- |
| `REQ-ICON-024` | Icons resolve entirely in the browser. The portal issues **no** request to its own backend to resolve an icon. | A page load with 20 apps makes zero requests to any `/api/*icon*` path; the only image requests go to the app hosts. |
| `REQ-ICON-025` | Candidates are derived in the browser from **every URL the app declares** — the resolver's pick first, then the rest. For each URL: `favicon.ico` in the app's directory, then the conventional origin paths in `ICON_PATHS` (root favicons, the `/static` family, `/web`, `/assets/favicons`, `/ui/assets/favicons`). Deduped, order preserved, first load wins. | An app with `[lan-ip, domain]` probes the LAN URL's candidates first, then the domain's. For `http://nas:8989/jellyfin/` the app-dir path is `/jellyfin/favicon.ico`, then the origin's five. |
| `REQ-ICON-026` | The icon reflects the client's reachability, decided by the `<img>` load itself — never by a `fetch` probe, which browsers restrict for private addresses. If this client cannot load any candidate, the letter glyph is shown; no icon is invented and no other party is asked. | With the app host unreachable from the browser, `.icon-fallback` is visible and no request leaves the browser to the portal. |
| `REQ-ICON-027` | `GET /api/favicon` is removed. | The route returns `404`; no code path in `frontend/js/api.js` references it. |
| `REQ-ICON-028` | Rendering never inserts an icon into a placeholder that has no parent. | Calling `resolveApp` with a parentless placeholder inserts no `img` and leaves the document unchanged. |
| `REQ-ICON-032` | When an app allows CORS, the client reads its HTML and uses the `<link rel="icon">` URLs the page declares — including an inline `data:image/` icon and a custom path — before falling back to nothing. | A CORS-enabled app declaring `/odd/spot.png` renders that icon, not the letter. |
| `REQ-ICON-031` | Every icon candidate load is abandoned after 10 s. A timeout means the host is not answering, so the rest of that URL's candidates are skipped. | With a host that accepts the connection and never answers first in the list, the next URL's icon renders and becomes the link. |
| `REQ-ICON-029` | The click target is the first declared URL whose icon loads, checked in `probe_urls` order; when no icon loads anywhere, the first URL a fallback `fetch` reaches; when none answers, the server's resolved URL. | With the first declared URL refused at the network layer and the second live, the card's `href` is the second URL. |

## Cache

| ID | Requirement | Acceptance criterion |
| --- | --- | --- |
| `REQ-ICON-014` | A failed load is remembered with a TTL, and is tried again after it expires. | An all-fail render writes an empty entry; once it is older than its TTL, the next render probes again. |
| `REQ-ICON-015` | A successful icon is remembered for its TTL and served without a network request on re-render. | Two renders in one page lifetime and one across navigation produce exactly one probe sequence. |
| `REQ-ICON-016` | Saving an app clears that app's cached icon entry. | After an admin save, the next render probes again. |
| `REQ-ICON-017` | Pre-change cache entries cannot suppress an icon after upgrade. | A browser holding the old `nasportal.favicons` map with a `none` sentinel shows the icon after the new code loads, with no manual storage clear. |
| `REQ-ICON-018` | No request storm: concurrent renders of the same app share one in-flight probe sequence. | Two placeholders for the same app in one render pass produce one probe sequence. |
| `REQ-ICON-023` | An installed PWA stops running the old client after the upgrade. The page already open during activation still uses the old script; the next navigation must not. | The service worker's precache name is bumped so activation drops the old `api.js`, and the next page load serves the new one. |

## Retired — superseded by `ADR-0002`

IDs are never reused. These described the withdrawn server-side lookup; they
carry no test and no code.

| ID | Was |
| --- | --- |
| `REQ-ICON-006`..`REQ-ICON-013` | `GET /api/favicon?app=<id>`, candidate order from a parsed page, fetch bounds |
| `REQ-ICON-019` | `Cache-Control: no-store` on that endpoint |
| `REQ-ICON-020` | `POST /api/scrape` `favicon` field becomes the first candidate |
| `REQ-ICON-021` | endpoint target validation (hostname, userinfo, scheme, redirects) |
| `REQ-ICON-022` | endpoint returns `[]` for an app with no URL |

## Non-requirements (explicit)

| ID | Not required | Reason |
| --- | --- | --- |
| `REQ-ICON-N1` | An icon for an app the browser cannot load: mixed content (HTTPS page, HTTP icon), untrusted certificate, unreachable host. | That is the rule, not a defect (`REQ-ICON-026`). |
| `REQ-ICON-N2` | Discovering `<link rel="icon">` paths. | Impossible in the browser: reading a cross-origin page is blocked by CORS. `ADR-0002`. |
| `REQ-ICON-N3` | Any server-side icon state: byte cache, URL cache, disk cache. | The browser is the only cache (`REQ-ICON-024`). |
| `REQ-ICON-N4` | Picking the "best" icon by `sizes`, or `og:image`. | Not needed; adds wrong-icon risk. |
