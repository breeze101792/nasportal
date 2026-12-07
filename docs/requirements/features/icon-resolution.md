# Feature — icon resolution and click target

## State

An app renders in exactly one of three icon states:

| State | DOM | When |
| --- | --- | --- |
| Icon | `img.icon` inside the card/row | a candidate fired `load` |
| Letter | `div.icon-fallback` | no candidate fired `load` |
| Pending | `div.icon-fallback` | probes in flight |

The letter glyph is the pending state; a late icon swaps in place. There is no
spinner and no error UI.

The click target is the first declared URL this browser can reach. Until the
probe answers, the card links to the server's resolved URL.

## Resolution order

```
1. a.icon                       if set and not marked bad
2. for each declared URL, in order:
     favicon.ico in the app's directory, then the origin's conventional paths
     — the first <img> that fires load marks that URL reachable
     if nothing loads and the host is answering: CORS read, then its declared icons
3. letter glyph
```

Everything runs in the browser. Nothing is asked of the portal.

## Discovery through CORS

`fetch(url, {mode: "cors", credentials: "omit"})`, 2 s timeout, run **only
after** the conventional paths all miss. When the app sends
`Access-Control-Allow-Origin`, the page is readable and its own
`<link rel="icon">` (and `<base href>`, and an inline `data:` icon) are used —
SVG first, `og:image` last. When it does not, the fetch rejects and the
conventional list is all there is.

This is the only cross-origin read a browser permits. Most self-hosted apps do
not send the header, so the conventional list carries the load; the read is
cheap and covers the apps that do.

## The URL list

`appUrls(app)` = `app.probe_urls` when the server sent it, else
`app.url` + `app.urls`. The server builds `probe_urls` as: the resolved URL
first, then the stored `urls`, then the legacy `url`.

Why all of them: the resolver picks one URL from the request's source address,
which can be a proxy's, a VPN's, or a Docker bridge (`172.17.0.0/16` — reachable
from the NAS host, from no browser). Only the browser knows which URL answers,
so it orders them by trying.

## Image timeout

Every candidate load is time-boxed at 10 s (`IMAGE_TIMEOUT_MS`). A host that
drops packets neither loads nor errors, so without this the browser's own
connect timeout (tens of seconds) would hold the whole sequence. A `timeout`
also means the host is not answering at all, so the remaining paths on that URL
are skipped — one bad URL costs one timeout, not six.

## Reachability

**The `<img>` load is the signal.** An icon that loads proves this browser can
reach that URL, and its URL becomes the click target. This is deliberate:
browsers restrict `fetch`/XHR to private addresses from a public page (the
private-network policy), while an `<img>` is an unrestricted subresource. A
fetch-gated icon probe would hide icons the browser can plainly load
(`T-ICON-030`).

`fetch(url, {mode: "no-cors", cache: "no-store", credentials: "omit"})` with a
1.2 s timeout is used **only as a fallback**, when no URL produced an icon, so
an iconless app still links to a reachable URL. If it is restricted or times
out, the server's resolved URL stays.

With a single declared URL there is nothing to order: that URL is the link and
no reachability work is done.

## Candidate derivation per URL

Query, hash and credentials are stripped; a non-`http(s)` or unparsable URL
yields nothing.

Per URL, in order:

1. `favicon.ico` in the app's own directory
2. the origin paths in `ICON_PATHS`: root `favicon.ico`/`.png`/`.svg`, then the
   `/static` family (`favicon.*`, `img/favicon.*`, `icons/favicon.*`,
   `icons/icon.svg`, `icons/icon-192.png`, `img/icons/favicon.svg`,
   `logo.png`), `assets/favicons/apple-touch-icon.png`,
   `ui/assets/favicons/apple-touch-icon.png`, `web/favicon.ico`,
   `img/favicon.ico`, `images/favicon.ico`

| App URL | App-dir candidate | Origin candidates |
| --- | --- | --- |
| `http://nas:8989` | `http://nas:8989/favicon.ico` | same six paths |
| `http://nas:8989/jellyfin/` | `http://nas:8989/jellyfin/favicon.ico` | `.../favicon.ico`, `.../favicon.png`, `.../favicon.svg`, `.../web/favicon.ico`, `.../static/favicon.ico` |

The app-dir candidate comes **first**. For a subpath app, the origin root often
serves a different app's icon — the NAS UI's — and showing that would be worse
than showing nothing.

A URL whose icon is served from somewhere else still shows the letter; that is
the cost of having no discovery. Each app that fails costs six 404s, then backs
off to once a day.

The `favicon.ico` path is a convention, not a discovery. The browser cannot read
the app's HTML to find `<link rel="icon">`: a cross-origin `fetch` is blocked by
CORS and apps do not send `Access-Control-Allow-Origin` (`ADR-0002`).

## Algorithm

```
resolveApp(app, placeholder):
  urls = appUrls(app)
  if not urls: return ""
  key = app.id + "|" + urls[0]

  entry = cache.get(key)
  if entry and fresh(entry):
      if entry.v: await setIcon(placeholder, entry.v)
      return entry.u || urls[0]          # one network-free path

  res = await lookupApp(app, key, urls, gen, placeholder)   # one per app per pass
  return res.url || urls[0]
```

`lookupApp`, shared through `_inflight`:

```
1. stored icon
     if app.icon loads -> link = firstReachable(urls)
                          cache {v: app.icon, u: link}; return
     else                 mark bad 24 h, console.warn, continue

2. link = ""; icon = ""
   for url in urls:
       for cand in iconCandidatesFor(url):
           status = await waitLoad(img)          # "ok" | "error" | "timeout"
           if status == "ok": loaded = cand; break
           if status == "timeout": break         # skip the rest of this URL
       if not loaded and not timed_out:
           for cand in await discoverIconUrls(url):   # CORS only
               if await waitLoad(img) == "ok": loaded = cand; break
       if not loaded: continue
       if not link: link = url
       if not stored: icon = loaded; break
       break

   if not link and len(urls) > 1:
       link = first url where await probeUrl(url)    # fallback only

3. cache {v: icon, u: link}; insert icon if one loaded
```

`setIcon` is the only insertion primitive: a detached `img.icon`, replaced into
the placeholder only after `load`. A placeholder with no parent is never
touched.

The link becomes the first URL that answered, even when that URL has no icon —
the icon may still come from a later URL that also answered. The link is never a
URL the app did not declare.

## Cache entry

Shape: `contracts/schemas.md` `S-3`. TTLs: `MOD-1002`.

| Entry kind | TTL |
| --- | --- |
| hit (`v != ""`) | 7 d |
| empty (`v == ""`) | `min(15 min × 2^(tries-1), 24 h)` |
| bad stored icon | 24 h |

`u` (the chosen link) is stored with either kind, so a re-render needs no probe
at all — not even for the link.

## Save and delete

`clearIconCacheForApp(appId)`:

1. removes store keys `appId|*` and `icon:appId|*`,
2. drops in-flight sequences for those keys,
3. increments `_gen[appId]`.

Step 3 stops a sequence that was already running from writing its old result
back after the clear.

## Edge cases

| Case | Behaviour |
| --- | --- |
| `a.icon` is a `data:image/...` URI | Loads natively. If it fails, keyed `icon:<id>\|d`, never by the URI. |
| `app.id` missing or empty | Return `""`; letter glyph. |
| App URL has no scheme | `new URL()` throws; skipped. |
| One declared URL | That URL is the link; its favicon is probed, nothing is ordered. |
| A stored icon and one declared URL | The icon is rendered and the link set with no probe at all. |
| No declared URL answers | Server's resolved URL as the link, letter glyph, cached with a TTL. |
| Two placeholders, same app, same render | One sequence, one set of probes. |
| Admin saves mid-session | Generation check discards the in-flight result. |
| App on a subpath | App-dir candidate first, so the origin's icon cannot win by accident. |
| Portal HTTPS, app HTTP | The probe rejects (mixed content) and the icon `<img>` fails; letter glyph. By design (`REQ-ICON-026`). |
