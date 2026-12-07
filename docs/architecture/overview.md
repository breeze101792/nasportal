# Architecture overview

## Components touched

| Component | File | Role in this change |
| --- | --- | --- |
| Client icon resolver | `frontend/js/api.js:82-244` | all resolution, probing, caching |
| Consumers | `frontend/js/portal.js:163-165`, `frontend/js/apps.js:158-160` | call sites only; both already mount the placeholder before resolving |
| Save path | `frontend/js/apps.js:721-760` | calls `clearIconCacheForApp` |
| Favicon route | `backend/routes/apps.py:521-540` | deleted |
| Service worker | `frontend/sw.js` | precache name bumped |

Nothing else changes. `backend/services/scraper.py`, `backend/services/networks.py`
and the resolver stay exactly as they are.

## Data flow

```
card/row render
   │
   ├─ a.icon set? ──yes──> <img src=a.icon> ──load──> done
   │                              └─error──> mark bad (24 h), continue
   │
   ├─ cache hit (fresh)? ──yes──> v==""?  ──yes──> letter glyph
   │                              └─no──> <img src=v> ──error──> remove, continue
   │
   └─ derive from app.url:
        <app dir>/favicon.ico
        <origin>/favicon.ico
          │
          └─ probe in order ──first load──> cache set → done
                             └─all fail──> cache empty (TTL) → letter

For each URL in the list, first a `no-cors` GET decides whether this browser
can reach it. The first URL that answers becomes the card's click target; the
icon is taken from the first candidate that loads on any URL that answers.
```

Every arrow after the render is a browser request to the **app host**. The
portal backend is not in this diagram.

## Boundaries

| Boundary | Kind | Doc |
| --- | --- | --- |
| `faviconCache` browser store | internal, but survives upgrades → treated as a contract | `contracts/schemas.md` `S-3` |
| `resolveApp` / `clearIconCacheForApp` | internal module PROVIDES | `architecture/modules/icon-resolver.md` |
| `GET /api/favicon` | removed | `contracts/api.md` |

## Modularization decision

**No new module, and one module fewer than the previous draft.**

`MOD-1002` is the only module in this change: the icon section of
`frontend/js/api.js`. Its public surface is exactly two names, `resolveApp` and
`clearIconCacheForApp`; everything else in that file (`api`, `el`, `safeUrl`,
the top-link renderer) is outside the module.

The scraper is not part of this change at all. Removing the server-side lookup
removed the only reason to touch `backend/services/scraper.py`, so its module
doc was deleted rather than kept as a description of unchanged code.

Triggers checked: no duplication (both pages already call `resolveApp`), no
portability need, no contributor split, no real-time path. The change is one
module rewritten, one route deleted, one constant bumped.

## Dependency direction

`frontend/js/portal.js` → `api.js` (`resolveApp` only).
`frontend/js/apps.js` → `api.js` (`resolveApp`, `clearIconCacheForApp`).
`api.js` → browser APIs and the DOM. **No dependency on `/api/*` for icons.**

The backend keeps `routes/apps.py` → `services/scraper.py` for `POST /api/scrape`
only; that is unchanged and outside this change.

## What does not change

- The resolver (`_resolve_apps`, `resolve_url`, `_swap_host`). The browser still
  receives the URL resolved for the visitor and uses it as the probe base — which
  is exactly the URL the card links to.
- `POST /api/scrape`, the add form, and the rule that the server never writes
  `apps.json.icon`.
- `apps.json` schema.
- CSS. Icons use the existing `.card .icon` / `.app-row .icon` rules.
