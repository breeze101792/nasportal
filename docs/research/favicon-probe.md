# Research — favicon behaviour probe

> **Status:** these probes were run against the *previous* (server-side) design.
> The final design is client-only (`ADR-0002`), so Findings 1 and 2 explain why
> the server lookup was removed rather than describing a fix. Finding 3 (the
> permanent cache) and Finding 4 (`rel` matching) still apply to the shipped
> code path. Finding 5 records a framework fact, unrelated to the decision.

Date: 2026-12-05. Method: ran the application's own
`backend/services/scraper.py::scrape` from
`.venv_nixlab/bin/python`, then fetched the returned candidate URL with the same
`User-Agent` and recorded status and `Content-Type`. Network: this workstation.
These are observations, not a spec.

## Finding 1 — a 2xx page is not enough (probe)

`scrape()` accepts any `resp.ok and resp.text`
(`backend/services/scraper.py:29`). A bot-challenge shell passes that test and
contains no icon link, so the code falls to `urljoin(base, "/favicon.ico")`
(`scraper.py:56`) without checking it.

| Host | Page fetch | Candidate returned | Candidate fetch |
| --- | --- | --- | --- |
| `www.fedex.com` | `200`, 1,756-byte shell, 1 `<link>`, no icon link | `https://www.fedex.com/favicon.ico` | `200 text/html` |

## Finding 2 — bot blocking forces a guess (probe)

72 probes. 14 page fetches were unreadable (401/403 or a shell); the code then
returned `<origin>/favicon.ico` for each. For 3 of them that URL is not an
image:

| Host | Page fetch | Candidate fetch |
| --- | --- | --- |
| `www.homedepot.com` | `403`, 371-byte body | `403 text/html` |
| `www.theguardian.com` | `403 text/plain` | `403 text/plain` |
| `www.epicgames.com` | `403` | `200 application/octet-stream` |

The other 11 guesses happened to be real images: `indeed.com` (401),
`reuters.com` (401), `wsj.com` (401), `bloomberg.com` (403), `forbes.com` (403),
`ebay.com` (403), `etsy.com` (403), `paypal.com` (403), `medium.com` (403),
`quora.com` (403), `imdb.com` (403). That is luck, not a design.

Every remaining probe resolved to a real image on the first try, so the happy
path is sound: `google`, `github`, `wikipedia`, `stackoverflow`, `reddit`,
`twitch`, `discord`, `bbc.co.uk`, `apple`, `netflix`, `mastodon.social`,
`gitlab`, `nytimes`, `openwrt.org`, `home-assistant.io`, `python.org`,
`duckduckgo`, `figma`, `chatgpt`, `amazon`, `twitter`, `instagram`, `facebook`,
`tiktok`, `linkedin`, `pinterest`, `walmart`, `spotify`, `dropbox`, `notion`,
`booking`, `airbnb`, `tumblr`, `salesforce`, `shopify`, `zoom`, `slack`,
`patreon`, `roblox`, `steampowered`, `zillow`, `weather.com`, `espn`, `target`,
`costco`, `ups`, `craigslist`, `glassdoor`, `cnn`, `bankofamerica`, `chase`,
`wellsfargo`, `usps`, `npr`, `hulu`, `disneyplus`, `vercel`, `render`,
`railway`, `digitalocean`. One probe (`192.168.1.1`) timed out and is excluded —
an unreachable host, not a code path.

`imdb.com` failed in one batch (`403`) and succeeded in another. Blocking is
per-request, so the same host can succeed or fail on the next visit. That is the
argument for a TTL instead of a permanent negative entry (`ADR-0003`).

Conclusion: the failures are not in parsing; they are in what the server does
when it cannot read the page.

## Finding 3 — the permanent-suppression path (code reading, not probe)

`attachIcon`'s `error` handler writes the `none` sentinel
(`frontend/js/api.js:181-192`), and nothing expires it
(`api.js:98-143`). One transient failure suppresses that app's icon for the life
of that browser profile. This cannot be reproduced by a server-side probe; it
is established from the code and asserted by
`tests/test_pages.py:164-212`.

## Finding 4 — BeautifulSoup matches `rel` lists

Probe with a fixture page:

```
rel="shortcut icon"  stored as ['shortcut', 'icon']
find("link", rel="icon")  -> matched the same element
```

So `attrs={"rel": rel}` is correct for multi-valued `rel`; the scraper's current
three `rel` strings are not the limitation.

## Finding 5 — Flask is threaded

`flask.Flask.run` in Flask 3.1.3 contains `options.setdefault("threaded", True)`.
The single-process deployment (`start.sh:90`) handles concurrent icon lookups;
no worker-count change is needed.

## Not established

- Mixed content and untrusted-certificate behaviour: not probed. Requires an
  HTTPS page and an HTTP or self-signed icon; depends on the deployment
  (open question Q-1).
- Whether `application/octet-stream` ICO bodies decode in every browser:
  inconsistent by browser and by `nosniff`; the safe assumption is "not
  guaranteed".
