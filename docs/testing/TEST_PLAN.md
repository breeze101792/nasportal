# Test plan

## Strategy

| Layer | Tool | Runs | Proves |
| --- | --- | --- | --- |
| client e2e | pytest + Playwright, real Chromium | host, CI (`-m e2e`) | resolution order, candidate derivation, cache TTL, fallback, no backend request |
| route | pytest + Flask test client | host, CI | the deleted endpoint returns 404 |

No scraper unit tests: `backend/services/scraper.py` is untouched. No hardware,
no on-target layer.

## Layout

- `tests/test_pages.py` — Playwright e2e (existing file, rewritten icon tests).
- `tests/test_api.py` — one new test for the removed route.

## Fixtures

- A local HTTP fixture server with two bindable origins. It serves an image at
  `/favicon.ico`, at `/<app>/favicon.ico`, at a configured stored-icon path, and
  404s on demand. Two origins are needed for `T-ICON-005`, where the root icon
  must differ from the app-dir icon.
- `page.route` is used only to make a stored icon fail. Never to fake a
  candidate, or `T-ICON-004`/`T-ICON-005` would test the stub.
- TTL tests rewrite the stored `at` value. That is exactly the field the TTL
  reader reads, so the read path is exercised for real. No clock shim is added
  to production code. The write path is `T-ICON-012c`; backoff is
  `T-ICON-012b`.
- Setup clears both `nasportal.favicons` and `nasportal.favicons.v2`.

## Commands

```
.venv_nixlab/bin/python -m pytest -m "not e2e"     # route
.venv_nixlab/bin/python -m pytest -m e2e           # browser
```

(`.venv/bin/python` in this checkout points at a missing interpreter; see
`operations/build.md`.)

## Rewritten existing tests

| Test | Change |
| --- | --- |
| `tests/test_pages.py:86-110` ("stored icon → zero /api/favicon calls") | keep the "stored icon used as-is" half; the fallback half becomes `T-ICON-002` |
| `tests/test_pages.py:164-212` ("failed image cached, never retried") | split into no-retry-within-TTL (`T-ICON-011`) and retry-after-TTL (`T-ICON-012`) |
| `localStorage.removeItem('nasportal.favicons')` (`test_pages.py:98,120,186,196`) | clear both keys |
| `page.route("**/api/favicon*", …)` stubs | delete; the endpoint is gone, so a stub would hide a regression |

## Exit criteria

- Every active `REQ-ICON-*` has a passing `T-ICON-*` (`testing/trace.md`).
- No test reaches the public internet.
- `-m "not e2e"` completes in <5 s.
