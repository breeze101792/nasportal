# ADR-0003 — The icon cache expires, and its storage key is bumped

Status: accepted · Date: 2026-12-05

## Decision

1. A failed load is written `{v: "", at, tries}`, never as a permanent sentinel.
2. The storage key becomes `nasportal.favicons.v2`.
3. The stored-icon negative cache is separate: `icon:<app id>|<icon url>`, or
   `icon:<app id>|d` for a `data:` icon.
4. The empty TTL is short — 15 min, doubling to a 24 h cap — because the icon
   reports reachability.

## Why

Today `attachIcon`'s `error` handler writes the permanent `none` sentinel
(`frontend/js/api.js:181-192`) and the cache never expires (`api.js:98-143`).
One transient failure — app down at first visit, VPN off, laptop off-LAN —
suppresses that app's icon forever in that browser, with no way back short of
clearing storage. That is the reported "some apps never get an icon" behaviour.

The permanence was deliberate: it stopped an earlier infinite retry loop
(asserted by `tests/test_pages.py:164-212`). A TTL keeps the loop closed without
the permanent damage.

Bumping the key is deliberate. The v1 map is keyed by app URL and holds `none`
sentinels with no timestamp, so a v1 entry is indistinguishable from a correct
"no icon" answer. Not reading it is correct by construction: `REQ-ICON-017`
holds with zero migration code, at the cost of one re-probe per app per browser.

The short empty TTL follows from the reachability rule (`REQ-ICON-026`): a NAS
reboots, a laptop joins the VPN, an app comes back. Fifteen minutes recovers
without user action. Doubling stops a dead host from being probed on every
render.

## Consequences

- Every app is probed once after the upgrade.
- A dead host is retried at most every 15 min, then 30, 60, …, capped at 24 h.
- A re-render within the TTL probes nothing (`REQ-ICON-015`).
- The v1 key is deleted once per page load by the resolver; nothing reads it.

## Alternatives rejected

| Alternative | Why not |
| --- | --- |
| Keep the permanent sentinel | causes the reported bug |
| Migrate v1 → v2 by re-reading the map | sentinels have no timestamp; any migration would guess |
| In-memory only (no localStorage) | every navigation re-probes; cross-page reuse is worth keeping |
| One fixed empty TTL | either too long to recover from a reboot or too short for a dead host |
