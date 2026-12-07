# MOD-1002 — client icon resolver

**Purpose:** render the best available icon for an app into a mounted
placeholder, entirely in the browser, and remember the outcome with a TTL.

**MUST NOT:** touch the DOM outside the placeholder it is handed, block the
render, issue a request to the portal backend, or write a permanent negative
entry.

**Dependencies:** none outside the browser. Same-file helpers `el()`
(`frontend/js/api.js:46`) and, for page chrome, nothing else. This module is a
*section* of `api.js`; its only public names are the two below.

**State owned:** localStorage `nasportal.favicons.v2` (`IF-1003`), the `_gen`
Map, the `_inflight` Map. All page lifetime, all private to the file.

## PROVIDES

### `resolveApp(app, placeholder)`

```
resolveApp(app: {id, url?, urls?, probe_urls?, icon?}, placeholder: HTMLElement) -> Promise<string>
```

| Field | Content |
| --- | --- |
| Purpose | Decide the app's click target, render its icon in place of `placeholder`, and return that target. |
| Parameters | `app` — an entry from `/api/apps` or `/api/apps/resolved`; reads `id`, `icon`, and the URL list (`probe_urls`, else `url`/`urls`). `placeholder` — a `div.icon-fallback` **already appended to its parent**. |
| Returns | the first declared URL this browser can reach, or the server's resolved URL when none answered. Never rejects. |
| Preconditions | `placeholder.parentNode !== null`. |
| Postconditions | Exactly one of: `placeholder` replaced by `img.icon`; `placeholder` left in place. A detached placeholder is never replaced. |
| Side effects | Reads/writes `nasportal.favicons.v2`; issues `no-cors` GETs and `<img>` loads to the app hosts only. |
| Context | Browser main thread. Never blocks; never rejects. |
| Timing | Synchronous on a cache hit; one image load per candidate on a miss. The winning load is inserted directly, so there is no second fetch to display it. |

If `app.id` is not a non-empty string, or the app has no URL: return `""`
immediately. No key, no probe, no cache write, letter glyph.

### `clearIconCacheForApp(appId)`

```
clearIconCacheForApp(appId: string) -> void
```

Drops every store entry whose key starts with `appId + "|"` or
`"icon:" + appId + "|"`, drops in-flight probe sequences for those keys, and
increments a per-app generation so a sequence already running cannot write its
result back after the clear. Called from the save path
(`frontend/js/apps.js:721-760`) and after a delete.

`faviconCache` is **not** exported. Only these two names are.

## Internal surface (private to `api.js`)

| Symbol | Contract |
| --- | --- |
| `waitLoad(img)` → `Promise<"ok"\|"error"\|"timeout">` | Attaches `load`/`error` listeners and a 10 s `IMAGE_TIMEOUT_MS` timer. On timeout it cancels the request with `img.src = "data:,"` (no extra network request) and resolves `"timeout"`. |
| `setIcon(placeholder, src)` → `Promise<boolean>` | Insert-only path for a stored icon or a cached hit. Creates a detached `img.icon`, resolves `true` on `load` and **then** replaces the placeholder; resolves `false` on `error` without touching the DOM. Never inserts before load. |
| `lookupIcons(key, appId, list, gen, placeholder)` → `Promise<{src, inserted}>` | The probe sequence. Loads each candidate in a detached `img`; on the first `load` it caches the URL and inserts that same node into `placeholder`, so the winning icon is fetched once. Returns `{src: "", inserted: false}` when every candidate fails. |
| `appUrls(app)` → `string[]` | `app.probe_urls`, else `app.url` + `app.urls`. Deduped, order preserved. |
| `iconCandidatesFor(url)` → `string[]` | App-dir `favicon.ico`, then the origin paths in `ICON_PATHS` (root favicons, the `/static` family, `/web`, `/assets/favicons`, `/ui/assets/favicons`). Strips query/hash/credentials, skips non-`http(s)` and unparsable URLs. Returns `[]` for an unusable URL. |
| `discoverIconUrls(url)` → `Promise<string[]>` | The only cross-origin read a browser allows: `fetch(url, {mode:"cors", credentials:"omit"})`, 2 s timeout, used only after the conventions miss. Returns `[]` when the app sends no `Access-Control-Allow-Origin`. |
| `declaredIconUrls(html, finalUrl)` → `string[]` | Parses the fetched HTML: `<base href>`, `<link rel~=icon>` (SVG first), then `og:image`. Resolves against the base; keeps `http(s)` and `data:image/` URLs. |
| `probeUrl(url)` → `Promise<boolean>` | Fallback only, used when no URL produced an icon. `fetch(url, {mode: "no-cors", cache: "no-store", credentials: "omit", signal})`, 1.2 s `AbortController` timeout. Resolves `true` when the host answered (any HTTP status), `false` on a network-layer failure. Never gates an icon: browsers restrict fetch to private addresses from a public page, while `<img>` is not restricted. |
| `lookupApp(app, key, urls, gen, placeholder)` → `Promise<{url, src, inserted}>` | The shared sequence: tries the stored icon, then walks the URLs in order, probes reachability, and keeps the first icon that loads. On total failure it logs `[icon] no candidate loaded` with the app id and every URL tried. Caches `{v: icon, u: link}`. |
| `faviconCache.get(key)` | `{v, u, at, tries}` or `null`. Read failure → `null`. |
| `faviconCache.set(key, url, link)` | `{v: url, u: link, at: Date.now(), tries: 0}`. |
| `faviconCache.setEmpty(key, link)` | `{v: "", u: link, at: Date.now(), tries: (prev.tries \|\| 0) + 1}`. `tries` is always ≥ 1. |
| `faviconCache.remove(key)` | Deletes the entry. Used when a cached URL turns out not to load, so the same render can re-probe. `set` is never called with `""`. |
| `faviconCache.fresh(entry)` | TTL rule below. |
| `faviconCache.isBadIcon(appId, iconUrl)` / `setBadIcon(...)` | Stored-icon negative cache, 24 h; key `icon:<appId>\|<iconUrl>`, or `icon:<appId>\|d` when `iconUrl` starts with `data:`. |
| `faviconCache.clearForApp(appId)` | The store half of `clearIconCacheForApp`. |

TTL constants, all in ms, all module-level:

| Constant | Value | Applies |
| --- | --- | --- |
| `HIT_TTL_MS` | `7 * 24 * 3600 * 1000` | `v != ""` |
| `EMPTY_BASE_MS` | `15 * 60 * 1000` | `v == ""`, base |
| `EMPTY_CAP_MS` | `24 * 3600 * 1000` | `v == ""`, cap |
| `BAD_ICON_MS` | `24 * 3600 * 1000` | bad stored icon |

Empty TTL = `min(EMPTY_BASE_MS * 2^(tries-1), EMPTY_CAP_MS)`, `tries >= 1`.

## REQUIRES

Nothing from the portal. `new URL`, `document.createElement`, `localStorage`,
and `Date.now`. No `fetch`, no `/api/*`.

## OWNS

- localStorage `nasportal.favicons.v2` and the removal of the v1 key.
- The `_gen` Map (app id → counter).
- The `_inflight` Map (key → probe sequence promise).

## INVARIANTS

- At most one icon node per card/row, because there is one insertion primitive.
- No request is made to the portal backend.
- The returned link is one of the app's declared URLs, never a synthesized one.
- Every store key contains `|`.
- A fresh `{v: ""}` entry is not re-probed before its TTL.
- A write is discarded when the app's generation changed after the probe began.
- A placeholder with no parent is never replaced.
- `_inflight` entries are removed when the sequence settles, success or failure.

## ERRORS

| Condition | Behaviour |
| --- | --- |
| `new URL()` throws | `iconCandidatesFor` returns `[]`; letter glyph; no write. |
| All candidates fail | `setEmpty(key)`; letter glyph; retry after TTL. |
| localStorage read/write throws | Cache miss / ignored write. Correct, just chatty. |
| `app.id` missing, or no URL | Return immediately; letter glyph. |
| Placeholder detached | `setIcon` resolves `false` without touching the DOM. |

## CONCURRENCY

Single JS thread. Two placeholders for one app in one render pass share one
probe sequence through `_inflight`. The browser coalesces identical `<img>` URLs
across apps by itself; no extra map is needed for that.

A save during a probe bumps `_gen`; the late continuation sees the stale
generation and discards its result.

## RESOURCES

localStorage: ~120 B per app per vantage point; a 60-app portal at two vantage
points is ~15 KB. `data:image/` stored icons are keyed by app id, never by their
URI. No memory held beyond one `Image` per in-flight probe, garbage-collected
when the promise settles.

## VERIFICATION

| Clause | Proof | Test |
| --- | --- | --- |
| Stored icon wins while it loads; survives a re-render | e2e | `T-ICON-001` |
| Stored icon 404 → derived candidate | e2e | `T-ICON-002` |
| First candidate that loads wins | e2e | `T-ICON-003` |
| Candidate derivation (subpath, root, no path) | e2e (in-page) | `T-ICON-004` |
| App-dir candidate precedes the origin root | e2e (fixture serving a different root icon) | `T-ICON-005` |
| No backend request during a page load | e2e (request listener on `/api/`) | `T-ICON-006` |
| All fail → letter, one sequence per TTL | e2e | `T-ICON-011` |
| Re-probe after TTL | e2e (rewrite `at`) | `T-ICON-012` |
| Backoff doubling and cap | e2e (preseed `tries`) | `T-ICON-012b` |
| Write stamps `at` | e2e | `T-ICON-012c` |
| One sequence across re-render and navigation | e2e | `T-ICON-013` |
| v1 entry cannot suppress | e2e (preseed v1) | `T-ICON-014` |
| Save clears; in-flight cannot resurrect | e2e | `T-ICON-015` |
| Concurrent renders share a sequence | e2e (in-page) | `T-ICON-016` |
| `data:` icon loads without a probe | e2e | `T-ICON-018` |
| Bad `data:` icon → key `icon:<id>\|d`, fallback | e2e | `T-ICON-018b` |
| Detached placeholder is never replaced | e2e (in-page) | `T-ICON-019` |

### Clauses with no test — `unverified`

- "at most one icon node per card" (holds by construction: one insertion
  primitive, replace not append).
- localStorage quota exhaustion beyond "the write is ignored".
