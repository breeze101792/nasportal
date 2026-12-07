# Flows

Each flow starts at the trigger the user sees and ends at a rendered icon or the
letter glyph.

## F-1 — First visit, app has no stored icon

**Trigger:** `/` or `/app` renders a card for an app with `icon: ""`.

1. `resolveApp(app, placeholder)` derives the cache key `app.id|<first url>`
   (`MOD-1002`).
2. Cache miss → walk `probe_urls` in order. For each URL: a `no-cors` GET says
   whether this browser can reach it (skipped when there is only one URL);
   the first that answers becomes the click target.
3. For each URL that answers, probe `favicon.ico` in the app's directory, then
   at the origin, with `<img>` load events. The first to fire `load` replaces
   the placeholder.
4. Store `{v: <icon url>, u: <link url>, at: now, tries: 0}`.

**Branches**
- App URL has no path (or a root path): the two candidates are the same URL and
  the list has one element.
- No app URL at all, or `app.id` missing → letter glyph, no probe.

**Failure/recovery:** all candidates fail → `{v: "", ...}`, letter glyph,
retried after the empty TTL.

No request goes to the portal backend. Every network request is the browser
asking the app host for an image.

## F-2 — Stored icon that does not load

**Trigger:** app has `icon: "https://…/logo.png"`, which 404s or is blocked.

1. `setIcon` builds a detached `<img src=icon>`; `error` fires and the node is
   never inserted.
2. The stored icon is recorded bad with a 24 h TTL: key
   `icon:<app id>|<icon url>`, or `icon:<app id>|d` for a `data:` icon (never key
   by the URI). A `console.warn` names the app.
3. Resolution continues at F-1 step 2.

**Branches**
- The derived candidates also fail → letter glyph (`REQ-ICON-005`).
- The stored icon was already marked bad and its TTL has not expired → skip
  straight to F-1 step 2, so no request is fired at the broken icon on every
  re-render.

**Failure/recovery:** after 24 h the stored icon is tried once more; if the
admin fixed the URL, it wins again (`REQ-ICON-003`).

## F-3 — The client cannot reach the app

**Trigger:** app host is down, the browser is on the wrong network, the portal is
HTTPS and the app is HTTP, or the certificate is untrusted.

1. The reachability probe rejects for every declared URL, so no icon is tried.
   There is no status code, no error detail, and no server to ask.
2. The entry becomes `{v: "", u: ""}`; the click target falls back to the
   server's resolved URL; the letter glyph stays.
3. After the empty TTL the probe runs again, so an app that comes back shows its
   icon within one TTL.

This is the designed behaviour, not a failure: the icon is a statement that
*this* client can reach the app (`REQ-ICON-026`).

## F-4 — Admin edits an app

**Trigger:** save on `/app` (`frontend/js/apps.js:721-760`).

1. `clearIconCacheForApp(app.id)` removes `app.id|*` and `icon:app.id|*`, drops
   in-flight probes for those keys, and bumps the app's generation.
2. The next render probes again. A probe that was already in flight sees the new
   generation and discards its result instead of writing it back.

**Branches**
- The admin sets a new stored icon → it is tried first.

## F-5 — Offline

**Trigger:** navigation while offline.

- Every candidate fails: the app host is unreachable and nothing is cached
  server-side. The letter glyph shows.
- A warm hit whose image is still in the browser HTTP cache renders normally,
  because the URL is known and the cache is local.
- The entry is written `{v: "", ...}` only when the probes actually ran; a
  warm hit that loads never rewrites.

## F-6 — Upgrade from the old cache

**Trigger:** browser holds `nasportal.favicons` from the previous version,
including `none` sentinels.

1. The new code reads `nasportal.favicons.v2` only (`ADR-0003`).
2. The first write removes `nasportal.favicons`.
3. Every app is probed once, then cached normally.

No migration reader: the old map is unreachable by construction, which is what
makes `REQ-ICON-017` true without code.
