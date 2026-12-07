# Build and test

## Runtime

Python 3.13, Flask 3.1.3 (`requirements.txt`). No build step: the frontend is
static files served by Flask (`backend/app.py:66-76`).

## Environment

`start.sh` creates `.venv_<hostname>` and installs `requirements.txt`
(`start.sh:65-90`). In this checkout:

| Path | State |
| --- | --- |
| `.venv` | broken — `bin/python3` points at a missing `/usr/bin/python3`; do not use |
| `.venv_nixlab` | working, has Flask/requests/bs4/pytest/playwright |

Use `.venv_nixlab/bin/python`, or run `./start.sh`, which provisions a fresh venv
for the host.

## Commands

| Task | Command |
| --- | --- |
| Start (LAN, port 8000) | `./start.sh` |
| Start on another port | `./start.sh --port 9000` |
| Debug + reload | `FLASK_DEBUG=1 ./start.sh` |
| Route tests | `.venv_nixlab/bin/python -m pytest -m "not e2e"` |
| Browser tests | `.venv_nixlab/bin/python -m pytest -m e2e` |
| All | `.venv_nixlab/bin/python -m pytest` |

`pytest.ini` declares the `e2e` marker and `testpaths = tests`.
`tests/conftest.py` defaults `NASPORTAL_CHROMIUM` to `/usr/bin/chromium` when it
exists. If it does not, point it at any Chromium binary, e.g.
`NASPORTAL_CHROMIUM=/etc/profiles/per-user/$USER/bin/chromium`, or run
`playwright install chromium`.

## Notes for the implementer

- `frontend/js/api.js` contains two literal NUL bytes today (lines 95 and 99,
  inside the old sentinel). Both lines are deleted by this change, so the file
  stops being classified as binary by `grep` and editors. The rest of the file is
  UTF-8 with em dashes; leave it that way.
- The service worker precaches `/js/api.js` (`frontend/sw.js:21`) and serves it
  stale-while-revalidate (`sw.js:65-81`). Bump the precache name
  `nasportal-shell-v1` → `nasportal-shell-v2` in all three places (install,
  activate, fetch) so an installed PWA runs the new client on its first load
  (`REQ-ICON-023`).
- `backend/services/scraper.py` is not touched. `POST /api/scrape` must keep
  working for the add form.
- The `.pyc` files under `backend/__pycache__` are stale artifacts, not part of
  the build.
