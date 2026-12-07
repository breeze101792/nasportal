# Test cases

`H` = host (pytest), `E` = e2e (Playwright, real Chromium). Every test runs
against local fixtures; none reaches the public internet.

Tests live in `tests/test_pages.py` (e2e) and `tests/test_api.py` (host). The
names below are the doc IDs; the pytest function name is in the second column.

## Client resolution — `tests/test_pages.py`

| ID | pytest | Given | Then |
| --- | --- | --- | --- |
| `T-ICON-001` | `test_icon_stored_icon_wins_and_survives_rerender` | stored icon on a reachable image | the icon renders, a reload keeps it, and the app host receives no `favicon.ico` request |
| `T-ICON-002` | `test_icon_broken_stored_icon_falls_back` | stored icon 404s, `favicon.ico` is served | the app-dir favicon renders |
| `T-ICON-004` | `test_icon_candidates_are_client_derived` | one subpath app, one root app | `/app1/favicon.ico` and `/favicon.ico` are each requested; the page made no `/api/favicon` request |
| `T-ICON-005` | `test_icon_app_dir_beats_origin_root` | subpath app, both paths served | the app-dir icon is used and the origin root is never requested |
| `T-ICON-011` | `test_icon_none_shows_letter_then_retries_after_ttl` | every candidate 404s | letter glyph; an empty entry with `v:""`, `tries>=1` and a fresh `at`; a second render inside the TTL does not probe |
| `T-ICON-012` | `test_icon_none_shows_letter_then_retries_after_ttl` | the empty entry aged past its TTL | the next render probes again |
| `T-ICON-012b` | `test_icon_empty_ttl_doubles_with_failures` | empty entry with `tries: 3` at 59 min, then 61 min | fresh at 59 min (no probe), stale at 61 min (probe) — 60 min = 15 min × 2² |
| `T-ICON-013` | `test_icon_one_probe_across_navigation` | a warm hit | navigating `/` → `/app` → `/` probes no extra icon |
| `T-ICON-014` | `test_icon_old_cache_key_cannot_suppress` | v1 `nasportal.favicons` preseeded with the `none` sentinel | the icon renders |
| `T-ICON-015` | `test_icon_save_clears_the_cached_miss` | empty entry cached; the app starts serving an icon; admin saves | the icon appears without waiting out the TTL |
| `T-ICON-016` | `test_icon_two_placeholders_share_one_probe` | two placeholders for one app in the same pass | one probe of `/app1/favicon.ico` |
| `T-ICON-018` | `test_icon_data_uri_needs_no_probe` | stored `data:image/png` icon | renders; no probe |
| `T-ICON-018b` | `test_icon_broken_data_uri_uses_short_key_and_falls_back` | broken `data:` icon | favicon renders; key is `icon:<id>\|d`; no key contains the URI |
| `T-ICON-019` | `test_icon_detached_placeholder_inserts_nothing` | placeholder with no parent | no `img` inserted; document unchanged |
| `T-ICON-025d` | `test_icon_falls_back_to_conventional_paths` | only `/web/favicon.ico` is served | that path renders (Jellyfin/Plex layout) |
| `T-ICON-025b` | `test_icon_probes_every_declared_url` | app declares an iconless URL first and a live one second | the first is probed, then the live one's icon renders — the resolver's pick is not the only URL tried |
| `T-ICON-032` | `test_icon_discovers_a_declared_icon_through_cors` | the app allows CORS and declares `/odd/spot.png` | that icon renders and becomes the link |
| `T-ICON-031` | `test_icon_skips_a_hanging_url` | a host accepts the connection and never answers, then a live URL | the first candidate times out, that URL is skipped, and the live URL's icon and link are used |
| `T-ICON-030` | `test_icon_does_not_depend_on_fetch` | `fetch` to the app is blocked (the private-network policy), `<img>` is not | the icon loads and its load still sets the click target |
| `T-ICON-029` | `test_link_uses_the_first_reachable_url` | app declares a refused URL first and a live one second | the card's `href` is the live URL and its icon renders |

## Route — `tests/test_api.py`

| ID | pytest | Given | Then |
| --- | --- | --- | --- |
| `T-ICON-025c` | `test_apps_payload_lists_every_url_to_probe` | app stored with `urls` plus a legacy `url` | `probe_urls` starts with the resolved `url` and also contains the legacy `url` the resolver ignores |
| `T-ICON-027` | `test_favicon_endpoint_is_removed` | any client | `GET /api/favicon` (all query shapes) returns `404` |
| `T-ICON-023` | `test_service_worker_precache_name_is_bumped` | any client | `GET /sw.js` names `nasportal-shell-v2` and never `v1` |

## Fixtures

- `icon_server` / `dead_icon_server` (`tests/conftest.py`): a second origin that
  serves `favicon.ico` paths and records every hit in `.hits`. Served images are
  cacheable, 404s are `no-store`, so `hits` is a probe count and not a count of
  display reloads.
- `dead_icon_server` starts serving nothing and has `.serve(path)` so a test can
  make an icon appear between two renders.
- TTL tests rewrite the stored `at` and `tries`. Those are the fields the TTL
  reader reads, so the read path is exercised for real; no clock shim exists in
  production code.
- Setup clears `nasportal.favicons.v2` implicitly via a fresh browser context;
  the v1 test seeds `nasportal.favicons` through an init script.

## Rewritten or removed existing tests

| Test | Change |
| --- | --- |
| old `test_app_page_icon_uses_stored_or_cached_live` | replaced by `T-ICON-001`..`005`, `011`..`016` |
| old `test_app_page_icon_marks_failed_image_in_cache` | replaced by `T-ICON-011` + `012` |
| `test_favicon_public_no_auth_needed`, `test_favicon_returns_url_from_scraper`, `test_favicon_empty_url_returns_empty_favicon`, `test_favicon_rejects_non_http_scheme` | deleted with the endpoint; replaced by `T-ICON-027` |

## Unverified

| Item | Why |
| --- | --- |
| `REQ-ICON-016` in-flight clause (generation guard) | `T-ICON-015` proves the clear, not the race. Forcing a save while a probe is mid-flight needs a controllable, stalled image response; not worth the harness. The guard is 6 lines and has no other caller. |
| Mixed content, untrusted certificate | environment-dependent; the outcome is the designed one (`REQ-ICON-N1`) |
| `<link rel="icon">` discovery | not implemented (`REQ-ICON-N2`) |
| localStorage quota exhaustion | degraded path only; the write is ignored |
