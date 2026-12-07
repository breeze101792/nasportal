# Data model

No server-side data changes. `apps.json` keeps `icon: str` exactly as today
(`backend/routes/apps.py:299-306` — the server never writes it). The change adds
one browser store and removes one server endpoint.

## Browser store — `nasportal.favicons.v2`

Shape and validation: `contracts/schemas.md` `S-3`. This doc owns lifetime and
ownership only.

- One JSON object under one key; every entry is independent.
- An entry survives page loads. It expires **at read time** by TTL, never by a
  timer — no background sweeper exists.
- The store is written only by `MOD-1002`; the save path may delete entries.
- Each entry also carries `u`, the declared URL the browser reached, which the
  card uses as its click target. It shares the entry's TTL.
- Nothing in the store is sent to the server. It holds URLs, not images.

| Entry kind | TTL | Rationale |
| --- | --- | --- |
| hit (`v != ""`) | 7 d | icons change rarely |
| empty (`v == ""`) | `min(15 min × 2^(tries-1), 24 h)` | the icon reports reachability; recover quickly, but do not probe on every render |
| bad stored icon | 24 h | the admin may fix the URL; retry daily |

### Old store — `nasportal.favicons` (v1)

Flat `{ "<app url>": "<favicon url>" | "\u0000none" }`, no timestamp. **Read by
nothing** after this change, and removed once per page load by the resolver. Nothing migrates:
old keys cannot match the new `id|url` shape, so a poisoned v1 entry cannot
suppress an icon (`REQ-ICON-017`).

## Server entities

| Entity | Change |
| --- | --- |
| `apps.json` app object | none — `id, title, urls[], url, icon, group, description, order` |
| `GET /api/favicon` | **removed** (`ADR-0002`). The path is unused; no stored data depends on it. |
| `POST /api/scrape` | unchanged — `{title, description, favicon, url}`. The add form ignores `favicon`. |
| `probe_urls` | response-only, added by `_resolve_apps`: every URL the app declares, resolved first. Never stored, never round-tripped. |

## Lifetime summary

| Data | Where | Written by | Lifetime |
| --- | --- | --- | --- |
| `apps.json.icon` | server config | admin | until edited |
| resolved icon URL | browser localStorage | client | 7 d per vantage point |
| "no icon" | browser localStorage | client | 15 min → 24 h backoff |
| icon bytes | browser HTTP cache | browser | browser policy |

There is no server-side icon cache and no server-side icon state of any kind
(`REQ-ICON-N3`).
