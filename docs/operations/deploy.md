# Deploy and upgrade

## What runs

One Flask process: `exec "$VENV/bin/python" backend/app.py` (`start.sh:90`).
Listens on `0.0.0.0:$PORT` (default 8000), `threaded=True` by default in Flask
3.1.3. State lives in `CONFIG_DIR` (`NASPORTAL_CONFIG`, default `<repo>/config`):
`apps.json`, `auth.json`, `settings.json`, `secret.json`.

## Deploy steps

1. Stop the process.
2. Replace `backend/` and `frontend/` files.
3. Start again (`./start.sh`).
4. Hard-reload one browser tab.

No config migration. No data migration.

## Upgrade notes for this change

| Item | Effect |
| --- | --- |
| `apps.json` | untouched |
| `GET /api/favicon` | the route is gone; a stale tab that calls it gets `404`. The client treats that as "no icon" and shows the letter until reload. |
| Browser cache | key moves to `nasportal.favicons.v2`; the old map is ignored and removed on first write. Every app is probed once per browser. |
| Service worker | precache name bumped to `nasportal-shell-v2` and `/js/`, `/css/` are now **network-first**, so a plain reload after an upgrade runs the new client. The page already open keeps the old script until it reloads. Activation deletes `v1`. |
| `POST /api/scrape` | unchanged; the add form is unaffected |
| `backend/services/scraper.py` | unchanged; no restart-order concerns |
| Rollout order | none required — the browser ignores the old store key and the server keeps no icon state |

## Rollback

Revert the commit, start again, hard-reload. Leave the service worker cache name
alone: `v2` on the old code is harmless (it just recaches the old shell). The v2
favicon store is ignored by the old client, which reads v1. No data is lost.

## Health check

```
curl -s 'http://127.0.0.1:8000/api/apps' | head -c 200
curl -s -o /dev/null -w '%{http_code}\n' 'http://127.0.0.1:8000/api/favicon'
```

The second must print `404`. Anything else means the old route is still present.

## Resource notes

- No server-side work per icon. The browser issues image requests directly to the
  app hosts; the portal serves only its static files.
- Nothing is written to disk by this feature. No cache to grow, nothing to prune.
