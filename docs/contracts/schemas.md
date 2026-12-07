# Schemas

Normative shapes. Validation rules are listed with each schema; a producer that
violates them is a bug, a consumer that trusts them is a bug.

## S-1 — `IF-1001` response — retired

No such response exists. `GET /api/favicon` is removed (`ADR-0002`).

## S-2 — `IF-1002` response (unchanged)

```json
{ "title": "", "description": "", "favicon": "", "url": "" }
```

All four are strings, possibly empty. `favicon` is `""` only when `url` was
empty. No client reads `favicon`.

## S-3 — `IF-1003` browser store

LocalStorage key `nasportal.favicons.v2`. One JSON object:

```json
{
  "4f2a…|http://192.168.1.20:8989": { "v": "http://192.168.1.20:8989/favicon.ico", "u": "http://192.168.1.20:8989/", "at": 1764979200000, "tries": 0 },
  "4f2a…|https://sonarr.example.com": { "v": "", "u": "", "at": 1764979200000, "tries": 2 },
  "icon:4f2a…|https://cdn.example/logo.png": { "v": "", "at": 1764979200000, "tries": 0 }
}
```

| Rule | Detail |
| --- | --- |
| Key form | `<app id>\|<resolved url>`, or `icon:<app id>\|<icon url>`, or `icon:<app id>\|d` for a `data:` icon |
| Key invariant | contains `\|`; keys without it belong to the retired v1 store |
| `v` | an `http(s)` URL that loaded, or `""` for known-empty |
| `u` | the declared app URL this browser reached, used as the click target; `""` when none answered |
| `at` | integer ms since epoch, `Date.now()` at write |
| `tries` | integer ≥ 0, consecutive all-fail count; ≥ 1 for an empty entry |
| Unknown fields | ignored on read, dropped on write |
| Legacy values | a bare string where an object is expected is treated as absent, never used as a URL |
| Read failure | `JSON.parse` throw or wrong top-level type → `{}` |
| Write failure | swallowed (private mode, quota) |

Versioning: any change to the entry shape or key form bumps the store key
(`v2` → `v3`). Never migrate in place. The resolver removes the
previous map once per page load; `REQ-ICON-017` only requires that the old key
is never *read*.

## S-4 — `apps.json` app object (unchanged)

`id: str`, `title: str`, `urls: [str]`, `url: str`, `icon: str`,
`group: str`, `description: str`, `order: int`.

The client reads `id`, `url`, `urls[0]`, `icon`; nothing else matters to this
change. `icon` is admin-set only — the server never writes it
(`backend/routes/apps.py:299-306`).
