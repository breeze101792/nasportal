"""End-to-end page tests: drive the real Flask server with Chromium via Playwright.

One test per page. ``test_app_page_shows_added_app`` is the regression for the
bug where /app showed nothing because the raw /api/apps object (not its ``apps``
array) was rendered.
"""
import json

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import expect


def _setup_login(page, base_url, password="e2epw"):
    """Run first-run setup through the login page; lands logged-in on /."""
    page.goto(f"{base_url}/login")
    expect(page.locator("#title")).to_have_text("Set up your portal")
    page.fill("#pw", password)
    page.click("#form button[type=submit]")
    page.wait_for_url(f"{base_url}/")


# Inline icon so a card for a fake host never probes a real favicon.ico.
# The probe is harmless but would add noise to the request assertions.
_APP_ICON = "data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciLz4="


def _add_app(page, title, urls):
    """Create an app through the JSON API — the multi-URL widget on
    /app is fiddly to drive from a test."""
    page.evaluate(
        """async ({title, urls, icon}) => {
             const r = await fetch('/api/apps', {
               method: 'POST',
               headers: {'Content-Type': 'application/json'},
               body: JSON.stringify({title, urls, icon}),
             });
             if (!r.ok) throw new Error('add failed: ' + r.status);
           }""",
        {"title": title, "urls": urls, "icon": _APP_ICON},
    )


@pytest.mark.e2e
def test_home_renders_engine_dropdown_and_empty_state(page, base_url):
    page.goto(f"{base_url}/")
    expect(page.locator("#brand")).to_have_text("My NAS")
    assert page.locator("#engine option").all_inner_texts() == ["Google", "Bing", "SearXNG"]
    expect(page.locator("#groups")).to_contain_text("No apps yet")


@pytest.mark.e2e
def test_app_page_shows_added_app(page, base_url):
    """Regression: /app must list an app that exists, not the empty state."""
    _setup_login(page, base_url)
    page.goto(f"{base_url}/app")
    expect(page.locator("#addBtn")).to_be_visible()

    page.click("#addBtn")
    page.fill("#f-title", "Sonarr")
    page.fill("#f-url", base_url)  # portal itself -> ping resolves fast & online
    page.click("#appForm button[type=submit]")

    expect(page.locator("#list")).to_contain_text("Sonarr")
    expect(page.locator("#list")).not_to_contain_text("No apps yet")

    # …and it now shows on the home grid too.
    page.goto(f"{base_url}/")
    expect(page.locator("#groups")).to_contain_text("Sonarr")


# ---- icons --------------------------------------------------------------
# An icon resolves entirely in the browser: the stored a.icon first, then
# favicon.ico on the app's own origin. The portal is never asked.


def _api_session(base_url, password="e2epw"):
    import requests
    s = requests.Session()
    r = s.post(f"{base_url}/api/auth/login", json={"password": password})
    assert r.status_code == 200, r.text
    return s


def _create_app(session, base_url, title, urls, icon=""):
    r = session.post(f"{base_url}/api/apps", json={"title": title, "urls": urls, "icon": icon})
    assert r.status_code == 201, r.text
    return r.json()


def _card_icon(page):
    return page.locator("#groups .card img.icon").first


def _resources(page):
    """Everything the page fetched, including images made by JS.

    Playwright's request events do not report those, so resource timing is the
    only reliable view of what the client asked for.
    """
    return page.evaluate(
        "() => performance.getEntriesByType('resource').map((e) => e.name)"
    )


def _wait_for_hits(origin, more_than, timeout=10.0):
    """Poll until the origin has served more than `more_than` requests."""
    import time
    deadline = time.monotonic() + timeout
    while len(origin.hits) <= more_than and time.monotonic() < deadline:
        time.sleep(0.05)
    return len(origin.hits)


def _age_cache(page, ms):
    page.evaluate(
        "(delta) => { const k = 'nasportal.favicons.v2';"
        "  const m = JSON.parse(localStorage.getItem(k) || '{}');"
        "  for (const key of Object.keys(m)) m[key].at = Date.now() - delta;"
        "  localStorage.setItem(k, JSON.stringify(m)); }",
        ms,
    )


@pytest.mark.e2e
def test_icon_stored_icon_wins_and_survives_rerender(page, base_url, icon_server):
    """REQ-ICON-001, REQ-ICON-003: a stored icon that loads is used as-is,
    and a re-render does not replace it with a probed favicon."""
    s = _api_session(base_url)
    _create_app(s, base_url, "Stored", [f"{icon_server.url}/app1/"],
                icon=f"{icon_server.url}/a.png")

    page.goto(f"{base_url}/")
    expect(_card_icon(page)).to_have_attribute("src", f"{icon_server.url}/a.png")

    page.reload()
    expect(_card_icon(page)).to_have_attribute("src", f"{icon_server.url}/a.png")

    probed = [h for h in icon_server.hits if h.endswith("favicon.ico")]
    assert probed == [], f"stored icon must not probe, saw {probed}"


@pytest.mark.e2e
def test_icon_broken_stored_icon_falls_back(page, base_url, icon_server):
    """REQ-ICON-002: a stored icon that fails to load falls through to the
    app's favicon instead of stopping at the letter glyph."""
    s = _api_session(base_url)
    _create_app(s, base_url, "Broken", [f"{icon_server.url}/app1/"],
                icon=f"{icon_server.url}/missing.png")

    page.goto(f"{base_url}/")
    expect(_card_icon(page)).to_have_attribute(
        "src", f"{icon_server.url}/app1/favicon.ico"
    )
    assert "/app1/favicon.ico" in icon_server.hits, icon_server.hits


@pytest.mark.e2e
def test_icon_candidates_are_client_derived(page, base_url, icon_server):
    """REQ-ICON-024, REQ-ICON-025: the list is derived from the app URL in
    the browser, and the portal backend is never asked for an icon."""
    s = _api_session(base_url)
    _create_app(s, base_url, "SubPath", [f"{icon_server.url}/app1/"])
    _create_app(s, base_url, "RootPath", [f"{icon_server.url}/"])

    page.goto(f"{base_url}/")
    page.wait_for_selector("#groups .card img.icon", timeout=10_000)

    assert "/app1/favicon.ico" in icon_server.hits, icon_server.hits
    assert icon_server.hits.count("/favicon.ico") == 1, icon_server.hits
    assert not [u for u in _resources(page) if "/api/favicon" in u], _resources(page)


@pytest.mark.e2e
def test_icon_probes_every_declared_url(page, base_url, icon_server, dead_icon_server):
    """REQ-ICON-025: the resolver's URL is a guess made from the request's
    source address, which can be a proxy's. The browser tries every URL the
    app declares and keeps the first one that loads."""
    s = _api_session(base_url)
    _create_app(s, base_url, "Multi", [
        f"{dead_icon_server.url}/app1/",
        f"{icon_server.url}/app1/",
    ])

    page.goto(f"{base_url}/")

    expect(_card_icon(page)).to_have_attribute(
        "src", f"{icon_server.url}/app1/favicon.ico"
    )
    assert dead_icon_server.hits, "the first (dead) URL should have been probed"


@pytest.mark.e2e
def test_icon_falls_back_to_conventional_paths(page, base_url, dead_icon_server):
    """REQ-ICON-025: when the icon is not at favicon.ico, the conventional
    paths are tried — this is how Jellyfin, Plex and others are covered."""
    s = _api_session(base_url)
    dead_icon_server.serve("/web/favicon.ico")
    _create_app(s, base_url, "Jellyfin", [f"{dead_icon_server.url}/jellyfin/"])

    page.goto(f"{base_url}/")

    expect(_card_icon(page)).to_have_attribute(
        "src", f"{dead_icon_server.url}/web/favicon.ico"
    )


@pytest.mark.e2e
def test_link_uses_the_first_reachable_url(page, base_url, icon_server, closed_url):
    """REQ-ICON-029: the click target is the first declared URL this browser
    can reach, not the server's pick."""
    s = _api_session(base_url)
    _create_app(s, base_url, "Ordered", [
        f"{closed_url}app1/",           # nothing listens here
        f"{icon_server.url}/app1/",
    ])

    page.goto(f"{base_url}/")

    expect(_card_icon(page)).to_have_attribute(
        "src", f"{icon_server.url}/app1/favicon.ico"
    )
    expect(page.locator("#groups .card .card-hit").first).to_have_attribute(
        "href", f"{icon_server.url}/app1/"
    )


@pytest.mark.e2e
def test_icon_does_not_depend_on_fetch(page, base_url, icon_server, closed_url):
    """REQ-ICON-026: browsers restrict fetch to private addresses from a
    public page, but <img> is not restricted. The icon must still load, and
    its load must still decide the click target."""
    s = _api_session(base_url)
    _create_app(s, base_url, "PrivateNet", [
        f"{closed_url}app1/",
        f"{icon_server.url}/app1/",
    ])
    port = icon_server.url.rsplit(":", 1)[1]
    page.add_init_script(f"""
      (() => {{
        const realFetch = window.fetch.bind(window);
        window.fetch = (u, o) => (String(u).includes(":{port}/")
          ? Promise.reject(new TypeError("blocked by private-network policy"))
          : realFetch(u, o));
      }})();
    """)

    page.goto(f"{base_url}/")

    expect(_card_icon(page)).to_have_attribute(
        "src", f"{icon_server.url}/app1/favicon.ico"
    )
    expect(page.locator("#groups .card .card-hit").first).to_have_attribute(
        "href", f"{icon_server.url}/app1/"
    )


@pytest.mark.e2e
def test_icon_skips_a_hanging_url(page, base_url, icon_server, slow_url):
    """REQ-ICON-031: a host that never answers must not stall the sequence.
    Its first candidate times out, the rest of that URL is skipped, and the
    next declared URL is used."""
    s = _api_session(base_url)
    _create_app(s, base_url, "Hanging", [
        f"{slow_url}app1/",            # accepts the connection, never answers
        f"{icon_server.url}/app1/",
    ])

    page.goto(f"{base_url}/")

    expect(_card_icon(page)).to_have_attribute(
        "src", f"{icon_server.url}/app1/favicon.ico", timeout=25_000
    )
    expect(page.locator("#groups .card .card-hit").first).to_have_attribute(
        "href", f"{icon_server.url}/app1/", timeout=25_000
    )


@pytest.mark.e2e
def test_icon_discovers_a_declared_icon_through_cors(page, base_url, cors_icon_server):
    """REQ-ICON-032: when the app allows CORS, the client reads its HTML and
    uses the <link rel=icon> the page declares, even at a custom path."""
    s = _api_session(base_url)
    _create_app(s, base_url, "Cors", [f"{cors_icon_server.url}/app/"])

    page.goto(f"{base_url}/")

    expect(_card_icon(page)).to_have_attribute(
        "src", f"{cors_icon_server.url}/odd/spot.png", timeout=15_000
    )
    expect(page.locator("#groups .card .card-hit").first).to_have_attribute(
        "href", f"{cors_icon_server.url}/app/"
    )


@pytest.mark.e2e
def test_icon_app_dir_beats_origin_root(page, base_url, icon_server):
    """REQ-ICON-025: for a subpath app, the origin root often serves a
    different app's icon, so it must not be tried first."""
    s = _api_session(base_url)
    _create_app(s, base_url, "Sub", [f"{icon_server.url}/app1/"])

    page.goto(f"{base_url}/")

    expect(_card_icon(page)).to_have_attribute(
        "src", f"{icon_server.url}/app1/favicon.ico"
    )
    assert "/favicon.ico" not in icon_server.hits, icon_server.hits


@pytest.mark.e2e
def test_icon_none_shows_letter_then_retries_after_ttl(page, base_url, dead_icon_server):
    """REQ-ICON-005, REQ-ICON-026, REQ-ICON-014: an app this browser cannot
    reach shows the letter, the miss is cached with a timestamp, and it is
    retried once the TTL expires."""
    s = _api_session(base_url)
    _create_app(s, base_url, "Dead", [f"{dead_icon_server.url}/app1/"])

    page.goto(f"{base_url}/")
    expect(page.locator("#groups .icon-fallback")).to_be_visible()
    page.wait_for_function("() => !!localStorage.getItem('nasportal.favicons.v2')", timeout=10_000)

    probed = list(dead_icon_server.hits)
    assert "/app1/favicon.ico" in probed and "/favicon.ico" in probed, probed

    entry = page.evaluate(
        "() => { const m = JSON.parse(localStorage.getItem('nasportal.favicons.v2') || '{}');"
        "  return Object.values(m)[0] || null; }"
    )
    assert entry and entry["v"] == "" and entry["tries"] >= 1, entry
    now_ms = page.evaluate("() => Date.now()")
    assert entry["at"] <= now_ms and entry["at"] > now_ms - 60_000, entry

    # A second render inside the TTL must not probe again.
    page.reload()
    page.wait_for_selector("#groups .card", timeout=10_000)
    page.wait_for_timeout(700)
    assert len(dead_icon_server.hits) == len(probed), (
        f"expected no re-probe within TTL, {len(probed)} -> {len(dead_icon_server.hits)}"
    )

    # Age the entry past the 15 min base TTL, then render again.
    _age_cache(page, 16 * 60 * 1000)
    page.reload()
    page.wait_for_selector("#groups .card", timeout=10_000)
    assert _wait_for_hits(dead_icon_server, len(probed)) > len(probed), (
        f"expected a retry after the TTL, hits stayed at {len(probed)}"
    )


@pytest.mark.e2e
def test_icon_empty_ttl_doubles_with_failures(page, base_url, dead_icon_server):
    """REQ-ICON-014: repeated failures back off (15 min, 30, 60, …), so a
    dead host is not probed on every render."""
    s = _api_session(base_url)
    _create_app(s, base_url, "Dead", [f"{dead_icon_server.url}/app1/"])

    page.goto(f"{base_url}/")
    page.wait_for_function("() => !!localStorage.getItem('nasportal.favicons.v2')", timeout=10_000)
    baseline = len(dead_icon_server.hits)
    assert baseline >= 1

    # Pretend this app has failed three times: the TTL is now 60 min.
    page.evaluate(
        "() => { const k = 'nasportal.favicons.v2';"
        "  const m = JSON.parse(localStorage.getItem(k) || '{}');"
        "  for (const key of Object.keys(m)) { m[key].tries = 3; m[key].at = Date.now() - 59 * 60 * 1000; }"
        "  localStorage.setItem(k, JSON.stringify(m)); }"
    )
    page.reload()
    page.wait_for_selector("#groups .card", timeout=10_000)
    page.wait_for_timeout(700)
    assert len(dead_icon_server.hits) == baseline, "a 59-minute-old entry is still fresh at tries=3"

    page.evaluate(
        "() => { const k = 'nasportal.favicons.v2';"
        "  const m = JSON.parse(localStorage.getItem(k) || '{}');"
        "  for (const key of Object.keys(m)) { m[key].tries = 3; m[key].at = Date.now() - 61 * 60 * 1000; }"
        "  localStorage.setItem(k, JSON.stringify(m)); }"
    )
    page.reload()
    page.wait_for_selector("#groups .card", timeout=10_000)
    assert _wait_for_hits(dead_icon_server, baseline) > baseline, "a 61-minute-old entry must expire"


@pytest.mark.e2e
def test_icon_one_probe_across_navigation(page, base_url, icon_server):
    """REQ-ICON-015: a cached hit is reused on another page and on reload."""
    _setup_login(page, base_url)
    s = _api_session(base_url)
    _create_app(s, base_url, "Cached", [f"{icon_server.url}/app1/"])

    page.goto(f"{base_url}/")
    expect(_card_icon(page)).to_have_attribute(
        "src", f"{icon_server.url}/app1/favicon.ico"
    )
    def icon_hits():
        return [h for h in icon_server.hits if h.endswith("favicon.ico")]

    first = len(icon_hits())

    page.goto(f"{base_url}/app")
    page.wait_for_selector("#list .app-row img.icon", timeout=10_000)
    page.goto(f"{base_url}/")
    page.wait_for_selector("#groups .card img.icon", timeout=10_000)

    assert len(icon_hits()) == first, (
        f"expected one probe across navigation, {first} -> {icon_hits()}"
    )


@pytest.mark.e2e
def test_icon_old_cache_key_cannot_suppress(page, base_url, icon_server):
    """REQ-ICON-017: a v1 entry with the none sentinel must not hide the
    icon after the upgrade."""
    s = _api_session(base_url)
    _create_app(s, base_url, "Upgraded", [f"{icon_server.url}/app1/"])
    app_url = f"{icon_server.url}/app1/"

    payload = json.dumps({app_url: "\u0000none"})
    page.add_init_script(
        f"localStorage.setItem('nasportal.favicons', {json.dumps(payload)});"
    )
    page.goto(f"{base_url}/")

    expect(_card_icon(page)).to_have_attribute(
        "src", f"{icon_server.url}/app1/favicon.ico"
    )


@pytest.mark.e2e
def test_icon_save_clears_the_cached_miss(page, base_url, dead_icon_server):
    """REQ-ICON-016: saving an app drops its cached result, so a freshly
    working icon appears without waiting out the 15 min TTL."""
    _setup_login(page, base_url)
    s = _api_session(base_url)
    _create_app(s, base_url, "Cold", [f"{dead_icon_server.url}/app1/"])

    page.goto(f"{base_url}/app")
    expect(page.locator("#list .app-row .icon-fallback").first).to_be_visible()
    page.wait_for_function("() => !!localStorage.getItem('nasportal.favicons.v2')", timeout=10_000)

    # The app starts serving its icon, then the admin saves the row.
    dead_icon_server.serve("/app1/favicon.ico")
    page.locator("#list .app-row").first.get_by_role("button", name="Edit").click()
    page.fill("#f-title", "Cold again")
    page.click("#appForm button[type=submit]")

    page.wait_for_function(
        "(src) => { const im = document.querySelector('#list .app-row img.icon');"
        "  return im && im.getAttribute('src') === src; }",
        arg=f"{dead_icon_server.url}/app1/favicon.ico",
        timeout=10_000,
    )


@pytest.mark.e2e
def test_icon_data_uri_needs_no_probe(page, base_url, icon_server):
    """REQ-ICON-001: an inline data: icon renders as-is."""
    s = _api_session(base_url)
    _create_app(s, base_url, "Inline", [f"{icon_server.url}/app1/"], icon=_APP_ICON)

    page.goto(f"{base_url}/")
    expect(_card_icon(page)).to_have_attribute("src", _APP_ICON)
    assert icon_server.hits == [], icon_server.hits


@pytest.mark.e2e
def test_icon_broken_data_uri_uses_short_key_and_falls_back(page, base_url, icon_server):
    """REQ-ICON-002: a broken data: icon is remembered under a constant key,
    never under its multi-KB URI, and resolution continues."""
    s = _api_session(base_url)
    app = _create_app(
        s, base_url, "BadInline", [f"{icon_server.url}/app1/"],
        icon="data:image/png;base64,AAAA",
    )

    page.goto(f"{base_url}/")
    expect(_card_icon(page)).to_have_attribute(
        "src", f"{icon_server.url}/app1/favicon.ico"
    )

    keys = page.evaluate(
        "() => Object.keys(JSON.parse(localStorage.getItem('nasportal.favicons.v2') || '{}'))"
    )
    assert any(k == f"icon:{app['id']}|d" for k in keys), keys
    assert not any("base64,AAAA" in k for k in keys), keys


@pytest.mark.e2e
def test_icon_two_placeholders_share_one_probe(page, base_url, icon_server):
    """REQ-ICON-018: two placeholders for one app in the same pass share a
    single probe sequence."""
    s = _api_session(base_url)
    page.goto(f"{base_url}/")  # page first, so the new app is not rendered
    app = _create_app(s, base_url, "Shared", [f"{icon_server.url}/app1/"])

    page.evaluate(
        """async (app) => {
             const mk = () => {
               const d = document.createElement('div');
               d.className = 'icon-fallback';
               document.body.appendChild(d);
               return d;
             };
             const a = mk();
             const b = mk();
             await Promise.all([resolveApp(app, a), resolveApp(app, b)]);
           }""",
        app,
    )
    assert icon_server.hits.count("/app1/favicon.ico") == 1, icon_server.hits


@pytest.mark.e2e
def test_icon_detached_placeholder_inserts_nothing(page, base_url, icon_server):
    """REQ-ICON-028: a placeholder that has no parent is never replaced, so
    a superseded render cannot inject a stray node."""
    s = _api_session(base_url)
    page.goto(f"{base_url}/")
    app = _create_app(s, base_url, "Detached", [f"{icon_server.url}/app1/"])

    before = page.evaluate("() => document.querySelectorAll('img.icon').length")
    page.evaluate(
        """async (app) => {
             const d = document.createElement('div');
             d.className = 'icon-fallback';
             await resolveApp(app, d);
             window.__detached = d;
           }""",
        app,
    )
    after = page.evaluate("() => document.querySelectorAll('img.icon').length")

    assert after == before
    assert page.evaluate("() => window.__detached.querySelector('img') === null")


@pytest.mark.e2e
def test_app_page_ping_shows_status(page, base_url):
    _setup_login(page, base_url)
    page.goto(f"{base_url}/app")
    page.click("#addBtn")
    page.fill("#f-title", "Portal")
    page.fill("#f-url", base_url)
    page.click("#appForm button[type=submit]")
    # ping fires on add; the row should show an "up" status with latency.
    expect(page.locator("#list")).to_contain_text("up ·")


@pytest.mark.e2e
def test_app_edit_form_url_input_is_text_selectable(page, base_url):
    """Regression: the URL <input> in the Edit form must let the user
    select text with the cursor (drag-to-highlight, then copy). It
    must NOT be hijacked by the row's drag handler.

    Cause: when ``<div class="url-line" draggable="true">``, the
    browser picks the row as the drag target on mousedown anywhere
    inside the row — including over the input — and the input never
    gets to start a text-selection. Fix: only the handle is
    draggable; the row and the input are explicitly draggable=false.
    """
    _setup_login(page, base_url)
    page.goto(f"{base_url}/app")
    page.click("#addBtn")
    page.fill("#f-title", "UrlSelect")
    page.fill("#f-url", "https://example.com/path/to/app")
    page.click("#appForm button[type=submit]")

    # Open the Edit form for the saved row.
    page.locator("#list .app-row").first.get_by_text("Edit").click()
    expect(page.locator("#formPanel")).to_be_visible()

    # The URL input must (a) be a text-type input so it accepts text
    # selection at all, and (b) NOT be wrapped in a draggable=true
    # parent that would hijack the mousedown.
    url_input = page.locator("#f-url .url-line input").first
    expect(url_input).to_have_attribute("type", "text")
    expect(page.locator("#f-url .url-line").first).to_have_attribute("draggable", "false")
    expect(page.locator("#f-url .url-line input").first).to_have_attribute("draggable", "false")
    # Only the handle should be the drag origin.
    expect(page.locator("#f-url .url-line .url-handle").first).to_have_attribute("draggable", "true")

    # Functional check: select the middle of the URL and confirm the
    # selection actually took. We use page.evaluate to call
    # setSelectionRange + read the selected substring, since simulating
    # a real mouse-drag across an input is flaky in Playwright.
    selected = page.evaluate(
        "() => { const i = document.querySelector('#f-url .url-line input');"
        "  i.focus(); i.setSelectionRange(8, 19);"
        "  return i.value.substring(i.selectionStart, i.selectionEnd); }"
    )
    assert selected == "example.com", f"expected to select 'example.com', got {selected!r}"


@pytest.mark.e2e
def test_app_edit_form_stays_open_after_save(page, base_url):
    """Regression: editing an existing app must keep the form open after
    save (same UX as Add), so the admin can tweak more fields and save
    again without re-clicking Edit. The form should refresh its fields
    from the server's response so any server-side normalization (icon
    auto-fetch, URL canonicalization) is reflected in the form.
    """
    _setup_login(page, base_url)
    page.goto(f"{base_url}/app")
    page.click("#addBtn")
    page.fill("#f-title", "EditMe")
    page.fill("#f-url", base_url)
    page.fill("#f-group", "Media")
    page.click("#appForm button[type=submit]")
    expect(page.locator("#formMsg")).to_contain_text("Saved")
    # Close the add form so we start from a clean state.
    page.click("#cancelBtn")
    expect(page.locator("#formPanel")).to_be_hidden()

    # Open the Edit form for the saved app.
    page.locator("#list .app-row").first.get_by_text("Edit").click()
    expect(page.locator("#formPanel")).to_be_visible()
    expect(page.locator("#f-title")).to_have_value("EditMe")
    expect(page.locator("#f-group")).to_have_value("Media")

    # Make a small change and save.
    page.fill("#f-title", "EditMe v2")
    page.click("#appForm button[type=submit]")
    expect(page.locator("#formMsg")).to_contain_text("Saved")

    # The form must STAY OPEN, not close. The new title must be
    # reflected in both the list and the form (i.e. the form
    # refreshed from the server response, not from a stale closure).
    expect(page.locator("#formPanel")).to_be_visible()
    expect(page.locator("#f-title")).to_have_value("EditMe v2")
    expect(page.locator("#list")).to_contain_text("EditMe v2")

    # Group retained across the edit-save (admin usually does batch edits
    # to the same group).
    expect(page.locator("#f-group")).to_have_value("Media")

    # A second edit on the same row lands too — the form didn't get
    # stuck after the first save.
    page.fill("#f-desc", "edited description")
    page.click("#appForm button[type=submit]")
    expect(page.locator("#formMsg")).to_contain_text("Saved")
    expect(page.locator("#formPanel")).to_be_visible()
    expect(page.locator("#f-desc")).to_have_value("edited description")

    # Cancel still closes the form (the user can leave at any time).
    page.click("#cancelBtn")
    expect(page.locator("#formPanel")).to_be_hidden()


@pytest.mark.e2e
def test_app_add_form_stays_open_and_keeps_group(page, base_url):
    """Adding keeps the form open for the next entry and retains the group
    field (so a batch to the same group doesn't require retyping it)."""
    _setup_login(page, base_url)
    page.goto(f"{base_url}/app")
    page.click("#addBtn")

    page.fill("#f-title", "Sonarr")
    page.fill("#f-url", base_url)
    page.fill("#f-group", "Media")
    page.click("#appForm button[type=submit]")

    # The panel stays visible (not closed after save)…
    expect(page.locator("#formPanel")).to_be_visible()
    # …the saved app shows in the list…
    expect(page.locator("#list")).to_contain_text("Sonarr")
    # …and the group field is retained while the other fields are cleared.
    expect(page.locator("#f-title")).to_have_value("")
    expect(page.locator("#f-url")).to_have_value("")
    expect(page.locator("#f-group")).to_have_value("Media")

    # A second add to the same group (without re-entering it) lands too.
    page.fill("#f-title", "Radarr")
    page.fill("#f-url", base_url)
    page.click("#appForm button[type=submit]")
    expect(page.locator("#list")).to_contain_text("Radarr")
    expect(page.locator("#f-group")).to_have_value("Media")
    # Closing explicitly still works.
    page.click("#cancelBtn")
    expect(page.locator("#formPanel")).to_be_hidden()

    # Grouped view is on by default, so the two apps with group "Media"
    # appear under a single titled section, and an app with a different
    # group lands under a separate title. The toggle's .active class
    # should also reflect the default.
    expect(page.locator("#groupedBtn")).to_have_class("btn active")
    expect(page.locator("#list .group-title")).to_have_count(1)
    expect(page.locator("#list .group-title")).to_have_text("Media")
    # Toggling the button off collapses the list to a flat row per app.
    page.click("#groupedBtn")
    expect(page.locator("#groupedBtn")).not_to_have_class("active")
    expect(page.locator("#list .group-title")).to_have_count(0)


@pytest.mark.e2e
def test_app_multi_select_group_and_delete(page, base_url):
    """Multi-select: pick two apps, set a shared group, then select and delete."""
    _setup_login(page, base_url)
    page.goto(f"{base_url}/app")
    expect(page.locator("#selectBar")).to_be_visible()

    # Add three apps. The form stays open after each save; waiting for the
    # "Saved" message (set at the end of the async handler, after it clears the
    # fields — and cleared to "Saving…" at the start) serializes the adds so a
    # next fill can't race the previous clear. Distinctive names avoid substring
    # matches in the has_text filters below.
    page.click("#addBtn")
    for name in ("AppA", "AppB", "AppC"):
        page.fill("#f-title", name)
        page.fill("#f-url", base_url)
        page.click("#appForm button[type=submit]")
        expect(page.locator("#formMsg")).to_contain_text("Saved")
    page.click("#cancelBtn")

    expect(page.locator("#list")).to_contain_text("AppA")
    expect(page.locator("#list")).to_contain_text("AppB")
    expect(page.locator("#list")).to_contain_text("AppC")
    expect(page.locator("#selCount")).to_have_text("0 selected")

    # Select AppA and AppC (skip AppB) via their checkboxes.
    page.locator("#list .app-row").filter(has_text="AppA").locator(".sel").check()
    page.locator("#list .app-row").filter(has_text="AppC").locator(".sel").check()
    expect(page.locator("#selCount")).to_have_text("2 selected")
    expect(page.locator("#selGroupBtn")).not_to_be_disabled()

    # Set a shared group via the bulk prompt (handler must be registered first).
    page.once("dialog", lambda d: d.accept("Media"))
    page.click("#selGroupBtn")
    page.wait_for_function("() => fetch('/api/apps').then(r=>r.json()).then(d=>d.apps.some(a=>a.group==='Media'))")
    # AppA and AppC now carry the group; AppB does not.
    expect(page.locator("#list .app-row").filter(has_text="AppA")).to_contain_text("Media")
    expect(page.locator("#list .app-row").filter(has_text="AppC")).to_contain_text("Media")

    # Select-all then delete everything.
    page.click("#selAll")
    expect(page.locator("#selCount")).to_have_text("3 selected")
    page.once("dialog", lambda d: d.accept())
    page.click("#selDelBtn")
    page.wait_for_function("() => fetch('/api/apps').then(r=>r.json()).then(d=>d.apps.length===0)")
    expect(page.locator("#list")).to_contain_text("No apps yet")
    expect(page.locator("#selCount")).to_have_text("0 selected")


@pytest.mark.e2e
def test_app_shift_range_select(page, base_url):
    """Shift-click a checkbox to select the whole range from the last clicked
    row to this one, in on-screen order. A bulk group-set clears the selection."""
    _setup_login(page, base_url)
    page.goto(f"{base_url}/app")
    page.click("#addBtn")
    for name in ("R1", "R2", "R3", "R4", "R5"):
        page.fill("#f-title", name)
        page.fill("#f-url", base_url)
        page.click("#appForm button[type=submit]")
        expect(page.locator("#formMsg")).to_contain_text("Saved")
    page.click("#cancelBtn")

    # Plain click selects one; shift-click a later row selects the range between.
    page.locator("#list .app-row").filter(has_text="R1").locator(".sel").click()
    expect(page.locator("#selCount")).to_have_text("1 selected")
    page.locator("#list .app-row").filter(has_text="R3").locator(".sel").click(modifiers=["Shift"])
    expect(page.locator("#selCount")).to_have_text("3 selected")
    # R2 was never clicked directly but is inside the range, so it's selected too.
    expect(page.locator("#list .app-row").filter(has_text="R2").locator(".sel")).to_be_checked()
    expect(page.locator("#list .app-row").filter(has_text="R4").locator(".sel")).not_to_be_checked()

    # Renaming the group of the selection clears the selection afterwards.
    page.once("dialog", lambda d: d.accept("Batch"))
    page.click("#selGroupBtn")
    page.wait_for_function("() => fetch('/api/apps').then(r=>r.json()).then(d=>d.apps.some(a=>a.group==='Batch'))")
    expect(page.locator("#selCount")).to_have_text("0 selected")
    expect(page.locator("#list .app-row").filter(has_text="R2").locator(".sel")).not_to_be_checked()


@pytest.mark.e2e
def test_settings_setup_and_identity_save(page, base_url):
    page.goto(f"{base_url}/settings")
    expect(page.locator("#setupPanel")).to_be_visible()
    page.fill("#setup-pw", "settingspw")
    page.click("#setupForm button[type=submit]")
    page.wait_for_selector("#content")

    expect(page.locator("#s-title")).to_have_value("My NAS")
    # Title auto-saves on input (debounced). Wait for the PUT to land
    # by polling /api/settings.
    page.fill("#s-title", "My Cool NAS")
    page.wait_for_function(
        "() => fetch('/api/settings').then(r=>r.json()).then(d=>d.portal_title==='My Cool NAS')"
    )

    page.goto(f"{base_url}/")
    expect(page.locator("#brand")).to_have_text("My Cool NAS")


@pytest.mark.e2e
def test_settings_engines_editor(page, base_url):
    _setup_login(page, base_url, "pw")
    page.goto(f"{base_url}/settings")
    page.wait_for_selector("#content")

    page.click("#addEngine")
    rows = page.locator(".engine-row")
    assert rows.count() == 4  # 3 defaults + 1 new
    last = rows.nth(3)
    last.locator("input").nth(0).fill("DuckDuckGo")
    last.locator("input").nth(1).fill("https://duckduckgo.com/?q=%s")
    # Engine rows auto-save on input (debounced). Wait for the PUT
    # to land by polling /api/settings until the new engine shows up.
    page.wait_for_function(
        "() => fetch('/api/settings').then(r=>r.json()).then(d=>(d.search_engines||[]).some(e=>e.url==='https://duckduckgo.com/?q=%s' && e.name==='DuckDuckGo'))"
    )

    assert "DuckDuckGo" in page.locator("#s-default option").all_inner_texts()
    page.goto(f"{base_url}/")
    assert "DuckDuckGo" in page.locator("#engine option").all_inner_texts()


@pytest.mark.e2e
def test_settings_theme_selector(page, base_url):
    """The Appearance theme selector switches light/dark live and persists
    automatically on change."""
    _setup_login(page, base_url)
    page.goto(f"{base_url}/settings")
    page.wait_for_selector("#content")

    sel = page.locator("#s-theme")
    expect(sel).to_have_value("dark")  # default

    # Changing the selector applies the theme immediately AND auto-saves
    # the change (no Save button to click).
    sel.select_option("light")
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    page.wait_for_function(
        "() => fetch('/api/settings').then(r=>r.json()).then(d=>d.theme==='light')"
    )

    # Switch back to dark and persist.
    sel.select_option("dark")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.wait_for_function(
        "() => fetch('/api/settings').then(r=>r.json()).then(d=>d.theme==='dark')"
    )

    # Persisted across reload (theme.js re-applies from localStorage, then
    # settings.js reconciles with the server).
    page.reload()
    page.wait_for_selector("#content")
    expect(sel).to_have_value("dark")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")


@pytest.mark.e2e
def test_settings_portal_width(page, base_url):
    """The portal-width slider previews live and auto-saves on input."""
    _setup_login(page, base_url)
    page.goto(f"{base_url}/settings")
    page.wait_for_selector("#content")

    inp = page.locator("#s-width")
    expect(inp).to_have_value("80")

    # Live preview: the slider shows the new value and the CSS var
    # updates. The server save is debounced; wait for the PUT to land.
    inp.fill("90")
    expect(page.locator("#s-width-val")).to_have_text("90%")
    assert page.evaluate(
        "getComputedStyle(document.documentElement).getPropertyValue('--portal-width').trim()"
    ) == "90%"
    page.wait_for_function(
        "() => fetch('/api/settings').then(r=>r.json()).then(d=>d.portal_width===90)"
    )

    # Persisted across reload.
    page.reload()
    page.wait_for_selector("#content")
    expect(page.locator("#s-width")).to_have_value("90")
    assert page.evaluate(
        "getComputedStyle(document.documentElement).getPropertyValue('--portal-width').trim()"
    ) == "90%"


@pytest.mark.e2e
def test_settings_background_color_applies_and_persists(page, base_url):
    """The custom background color is applied to the page on input and
    auto-persists (no Save button). The fix for the user's reported
    bug — the body::before scrim was painting a near-opaque layer on
    top of the custom color, hiding it; now the scrim is suppressed
    when a custom color is set."""
    _setup_login(page, base_url)
    page.goto(f"{base_url}/settings")
    page.wait_for_selector("#content")

    text = page.locator("#s-bg-color-text")
    expect(text).to_have_value("")  # default empty (theme background)

    # Type a color into the text field — the page background updates
    # immediately, and the value is auto-persisted (debounced).
    text.fill("#332211")
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(51, 34, 17)"
    page.wait_for_function(
        "() => fetch('/api/settings').then(r=>r.json()).then(d=>d.background_color==='#332211')"
    )

    # Reload and confirm: server returns the same color, the text input
    # is repopulated, and the page renders with the right background.
    page.reload()
    page.wait_for_selector("#content")
    expect(page.locator("#s-bg-color-text")).to_have_value("#332211")
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(51, 34, 17)"

    # The Clear button on the picker resets the preview to the theme
    # default and — once persisted — to the "no override" state.
    page.locator("#s-bg-color-clear").click()
    expect(page.locator("#s-bg-color-text")).to_have_value("")
    page.wait_for_function(
        "() => fetch('/api/settings').then(r=>r.json()).then(d=>d.background_color==='')"
    )


@pytest.mark.e2e
def test_home_layout_grouped_then_flow(page, base_url):
    """Grouped renders a titled section per group; Flow renders one continuous
    grid that fills each row, with the group shown on each card."""
    _setup_login(page, base_url)

    # Add two apps in different groups.
    page.goto(f"{base_url}/app")
    page.click("#addBtn")
    for name, grp in [("LayoutA", "G1"), ("LayoutB", "G2")]:
        page.fill("#f-title", name)
        page.fill("#f-url", base_url)
        page.fill("#f-group", grp)
        page.click("#appForm button[type=submit]")
        expect(page.locator("#formMsg")).to_contain_text("Saved")
    page.click("#cancelBtn")

    # Default (grouped): two titled sections, two grids.
    page.goto(f"{base_url}/")
    expect(page.locator("#groups .group-title")).to_have_count(2)
    assert page.locator("#groups .grid").count() == 2
    assert page.locator("#groups .card-group").count() == 0  # no per-card labels

    # Switch to flow via Settings (Portal panel). The layout selector
    # auto-saves on change (no Save button).
    page.goto(f"{base_url}/settings")
    page.wait_for_selector("#content")
    page.locator("#s-layout").select_option("flow")
    page.wait_for_function(
        "() => fetch('/api/settings').then(r=>r.json()).then(d=>d.home_layout==='flow')"
    )

    # Flow: a single grid, no group titles, group shown on each card.
    page.goto(f"{base_url}/")
    assert page.locator("#groups .grid").count() == 1
    expect(page.locator("#groups .group-title")).to_have_count(0)
    expect(page.locator("#groups .card-group")).to_have_count(2)
    expect(page.locator("#groups")).to_contain_text("G1")
    expect(page.locator("#groups")).to_contain_text("G2")


@pytest.mark.e2e
def test_home_layout_compact(page, base_url):
    """Compact renders each group as a labeled inline block (group
    name on top, cards in a flex row below), and multiple blocks sit
    side-by-side with flex-wrap. Each group keeps its own area; small
    groups don't waste a full width."""
    _setup_login(page, base_url)

    # Three groups with varying sizes — G1 has 2 apps, G2 has 1, G3
    # has 3. In compact mode each group is a separate block, and
    # all three blocks share one wrap row.
    page.goto(f"{base_url}/app")
    page.click("#addBtn")
    for name, grp in [("A1", "G1"), ("A2", "G1"), ("B1", "G2"),
                      ("C1", "G3"), ("C2", "G3"), ("C3", "G3")]:
        page.fill("#f-title", name)
        page.fill("#f-url", base_url)
        page.fill("#f-group", grp)
        page.click("#appForm button[type=submit]")
        expect(page.locator("#formMsg")).to_contain_text("Saved")
    page.click("#cancelBtn")

    # Switch to compact via Settings.
    page.goto(f"{base_url}/settings")
    page.wait_for_selector("#content")
    page.locator("#s-layout").select_option("compact")
    page.wait_for_function(
        "() => fetch('/api/settings').then(r=>r.json()).then(d=>d.home_layout==='compact')"
    )

    # Compact: one labeled block per group, no big grids. The
    # #groups root gets the .compact class (so CSS can use flex),
    # and each group is rendered as a .group-block with a title
    # and a .group-cards row inside.
    page.goto(f"{base_url}/")
    # The #groups root carries the .compact class so CSS can lay
    # its children out as inline blocks.
    expect(page.locator("#groups")).to_have_class("compact")
    # No big full-width grids in compact mode — each group block
    # has its own smaller .group-cards flex row.
    expect(page.locator("#groups .grid")).to_have_count(0)
    # Three group blocks, one per group, each with its own title.
    blocks = page.locator("#groups .group-block")
    expect(blocks).to_have_count(3)
    titles = blocks.locator(".group-title").all_inner_texts()
    assert "G1" in titles[0] and "G2" in titles[1] and "G3" in titles[2], titles
    # All 6 cards are rendered (1 .group-cards row per block).
    expect(page.locator("#groups .card")).to_have_count(6)
    # No per-card group label in compact mode — the group label
    # IS the block's title.
    expect(page.locator("#groups .card-group")).to_have_count(0)

    # Adjacent small groups sit on the same row: G1 (2 cards) and
    # G2 (1 card) are both small and their blocks share a line.
    # We assert by comparing y-coordinates: G1 and G2 blocks have
    # the same y (top edge); G3 (3 cards) may also be on the same
    # row, or on its own row depending on viewport width.
    g1 = blocks.nth(0).bounding_box()
    g2 = blocks.nth(1).bounding_box()
    # Both blocks start at roughly the same y (within a few px
    # to account for subpixel layout).
    assert abs(g1["y"] - g2["y"]) < 4, (g1, g2)


@pytest.mark.e2e
def test_home_cards_uniform_size_and_title_clamped(page, base_url):
    """Every card on the home page is the same fixed size (width and
    height), regardless of title length, in every layout. Titles
    longer than 2 lines are clamped with an ellipsis so the card
    height stays stable."""
    _setup_login(page, base_url)

    # Add apps with a mix of short and long titles. The long titles
    # would normally stretch the card height; with the 2-line clamp
    # they should be ellipsized and the card height should match the
    # short-title cards.
    page.goto(f"{base_url}/app")
    page.click("#addBtn")
    long_title = "A Very Long Application Name That Should Be Clamped To Two Lines Max"
    for name in ["Short", "Medium Name", long_title, "Another Short", long_title, "X"]:
        page.fill("#f-title", name)
        page.fill("#f-url", base_url)
        page.click("#appForm button[type=submit]")
        expect(page.locator("#formMsg")).to_contain_text("Saved")
    page.click("#cancelBtn")

    # Grouped layout: every card has the same width AND height.
    page.goto(f"{base_url}/")
    cards = page.locator("#groups .card")
    expect(cards).to_have_count(6)
    sizes = [cards.nth(i).bounding_box() for i in range(6)]
    widths = {round(s["width"]) for s in sizes}
    heights = {round(s["height"]) for s in sizes}
    assert len(widths) == 1, f"cards have different widths: {widths}"
    assert len(heights) == 1, f"cards have different heights: {heights}"

    # The clamped title is rendered with -webkit-line-clamp: 2, so
    # the long-title card's title element has the same height as a
    # 2-line title (~34px at 0.8125rem * 1.3 line-height). Without
    # the clamp it would be 3+ lines (~50px+).
    long_card_title = cards.filter(has_text="A Very Long").locator(".title")
    long_title_height = long_card_title.bounding_box()["height"]
    # The clamped height should be < 40px (2 lines at 0.8125rem *
    # 1.3 ≈ 17px each ≈ 34px). A 3rd line would push it to ~50px.
    assert long_title_height < 40, f"long title not clamped: height={long_title_height}"


@pytest.mark.e2e
def test_home_no_drag_handle(page, base_url):
    """The home page is read-only (guests see it too), so it shows
    no group drag handle. The /app page still has the handle for
    reordering groups; the home page does not."""
    _setup_login(page, base_url)
    page.goto(f"{base_url}/app")
    page.click("#addBtn")
    for name, grp in [("A1", "G1"), ("A2", "G2")]:
        page.fill("#f-title", name)
        page.fill("#f-url", base_url)
        page.fill("#f-group", grp)
        page.click("#appForm button[type=submit]")
        expect(page.locator("#formMsg")).to_contain_text("Saved")
    page.click("#cancelBtn")

    # Home: no drag handle on group titles.
    page.goto(f"{base_url}/")
    expect(page.locator("#groups .group-title")).to_have_count(2)
    expect(page.locator("#groups .group-title .drag-handle")).to_have_count(0)


@pytest.mark.e2e
def test_settings_show_resolved_kind_toggles_badge(page, base_url):
    """The debug toggle in Settings controls whether each card on the
    home page shows a small badge explaining its resolved-URL kind.
    Off by default (clean view); on, every non-``network`` card shows
    a label like "public IP" or "via translation"."""
    _setup_login(page, base_url)
    # One app — the test server's own URL parses as a public_ip on
    # 127.0.0.1 (loopback is excluded from local networks, so the
    # resolver falls through to tier 3 (public_ip) for the off-network
    # test client). The badge label is "public IP".
    page.goto(f"{base_url}/app")
    page.click("#addBtn")
    page.fill("#f-title", "BadgedApp")
    page.fill("#f-url", base_url)
    page.click("#appForm button[type=submit]")
    expect(page.locator("#formMsg")).to_contain_text("Saved")
    page.click("#cancelBtn")

    # Default (toggle off): no badge on the card.
    page.goto(f"{base_url}/")
    expect(page.locator("#groups")).to_contain_text("BadgedApp")
    expect(page.locator("#groups .card-kind")).to_have_count(0)

    # Flip the toggle on (auto-saves on change; no Save button).
    page.goto(f"{base_url}/settings")
    page.wait_for_selector("#content")
    expect(page.locator("#s-show-resolved-kind")).not_to_be_checked()
    page.locator("#s-show-resolved-kind").check()
    page.wait_for_function(
        "() => fetch('/api/settings').then(r=>r.json()).then(d=>d.show_resolved_kind===true)"
    )

    # Home now shows a badge.
    page.goto(f"{base_url}/")
    expect(page.locator("#groups")).to_contain_text("BadgedApp")
    expect(page.locator("#groups .card-kind")).to_have_count(1)
    expect(page.locator("#groups .card-kind")).to_have_text("public IP")

    # Toggle off — badge disappears (and the change is reflected
    # immediately on the home page after a reload).
    page.goto(f"{base_url}/settings")
    page.wait_for_selector("#content")
    expect(page.locator("#s-show-resolved-kind")).to_be_checked()
    page.locator("#s-show-resolved-kind").uncheck()
    page.wait_for_function(
        "() => fetch('/api/settings').then(r=>r.json()).then(d=>d.show_resolved_kind===false)"
    )
    page.goto(f"{base_url}/")
    expect(page.locator("#groups .card-kind")).to_have_count(0)


@pytest.mark.e2e
def test_settings_open_apps_in_new_tab_toggles_link_target(page, base_url):
    """The Open-apps-in-new-tab toggle in Settings controls whether
    clicking an app navigates the same tab (default, target=_self)
    or opens a new tab (target=_blank). Both the home page's card
    link and the /app page's Open button respect the setting.
    """
    _setup_login(page, base_url)
    page.goto(f"{base_url}/app")
    page.click("#addBtn")
    page.fill("#f-title", "ClickMe")
    page.fill("#f-url", base_url)
    page.click("#appForm button[type=submit]")
    expect(page.locator("#formMsg")).to_contain_text("Saved")
    page.click("#cancelBtn")

    # Default: setting is off, the /app Open button is target=_self.
    expect(page.locator("#list .app-row a.btn").first).to_have_attribute("target", "_self")
    # And the home page's card is also target=_self.
    page.goto(f"{base_url}/")
    expect(page.locator("#groups .card .card-hit").first).to_have_attribute("target", "_self")

    # Flip the toggle on (auto-saves on change; no Save button).
    page.goto(f"{base_url}/settings")
    page.wait_for_selector("#content")
    expect(page.locator("#s-open-apps-in-new-tab")).not_to_be_checked()
    page.locator("#s-open-apps-in-new-tab").check()
    page.wait_for_function(
        "() => fetch('/api/settings').then(r=>r.json()).then(d=>d.open_apps_in_new_tab===true)"
    )

    page.goto(f"{base_url}/")
    expect(page.locator("#groups .card .card-hit").first).to_have_attribute("target", "_blank")
    page.goto(f"{base_url}/app")
    expect(page.locator("#list .app-row a.btn").first).to_have_attribute("target", "_blank")

    # Flip back off — both pages go back to _self.
    page.goto(f"{base_url}/settings")
    page.wait_for_selector("#content")
    expect(page.locator("#s-open-apps-in-new-tab")).to_be_checked()
    page.locator("#s-open-apps-in-new-tab").uncheck()
    page.wait_for_function(
        "() => fetch('/api/settings').then(r=>r.json()).then(d=>d.open_apps_in_new_tab===false)"
    )

    page.goto(f"{base_url}/")
    expect(page.locator("#groups .card .card-hit").first).to_have_attribute("target", "_self")
    page.goto(f"{base_url}/app")
    expect(page.locator("#list .app-row a.btn").first).to_have_attribute("target", "_self")


@pytest.mark.e2e
def test_home_card_secondary_link_offers_domain_on_lan_primary(page, base_url):
    """show_alternate_url: a same-network visitor's card opens the LAN
    address and, once the toggle is on, shows the public domain as a
    second, smaller link. The card is a div with a stretched .card-hit
    overlay, so a click on the card itself — not just on the links —
    must still navigate.

    The LAN here is loopback, which the resolver trusts because the
    browser reached the portal on 127.0.0.1 (the Host header), not
    because of the server's interface table.
    """
    _setup_login(page, base_url)
    lan_url = f"{base_url}/app"
    _add_app(page, "Sonarr", [lan_url, "https://nas.example.test"])

    # Toggle off (the default): one link per card.
    page.goto(f"{base_url}/")
    expect(page.locator("#groups .card-hit")).to_have_attribute("href", lan_url)
    expect(page.locator("#groups .card-alt")).to_have_count(0)

    page.goto(f"{base_url}/settings")
    page.wait_for_selector("#content")
    expect(page.locator("#s-show-alternate-url")).not_to_be_checked()
    page.locator("#s-show-alternate-url").check()
    page.wait_for_function(
        "() => fetch('/api/settings').then(r=>r.json()).then(d=>d.show_alternate_url===true)"
    )

    page.goto(f"{base_url}/")
    expect(page.locator("#groups")).to_contain_text("Sonarr")
    expect(page.locator("#groups .card-hit")).to_have_attribute("href", lan_url)
    alt = page.locator("#groups .card-alt")
    expect(alt).to_have_count(1)
    expect(alt).to_have_attribute("href", "https://nas.example.test")
    expect(alt).to_have_text("domain")

    # Click the card's top padding — only the overlay is there.
    page.locator("#groups .card").first.click(position={"x": 65, "y": 10})
    page.wait_for_url(lan_url)


@pytest.mark.e2e
def test_home_card_secondary_link_hides_unreachable_lan(page, base_url):
    """A LAN URL on a network the visitor is not on is never offered —
    not as the card's link and not as the secondary link. The domain is
    the only thing shown for such an app."""
    _setup_login(page, base_url)
    _add_app(page, "Sonarr", ["http://10.31.1.9:8080", "https://nas.example.test"])

    page.goto(f"{base_url}/settings")
    page.wait_for_selector("#content")
    page.locator("#s-show-alternate-url").check()
    page.wait_for_function(
        "() => fetch('/api/settings').then(r=>r.json()).then(d=>d.show_alternate_url===true)"
    )

    page.goto(f"{base_url}/")
    expect(page.locator("#groups")).to_contain_text("Sonarr")
    expect(page.locator("#groups .card-hit")).to_have_attribute("href", "https://nas.example.test")
    expect(page.locator("#groups .card-alt")).to_have_count(0)


@pytest.mark.e2e
def test_app_open_button_uses_resolved_url(page, base_url):
    """The Open button on /app must point at the resolved URL —
    the same URL the portal home would surface for the same app
    under the 4-tier priority (same-net IP > domain > public IP
    > other-net IP). Before the fix, /api/apps returned the raw
    store (no ``url`` field for canonical apps), so ``a.url`` was
    ``undefined`` and ``safeUrl(undefined)`` returned ``"#"`` —
    the button was a dead link.

    The test adds an app with a single URL and asserts the
    href on /app is that URL — not ``"#"``. That's the smallest
    assertion that proves the fix: any non-``"#"`` href
    demonstrates that /api/apps now resolves per-visitor."""
    _setup_login(page, base_url)
    page.goto(f"{base_url}/app")
    page.click("#addBtn")
    page.fill("#f-title", "ResolveMe")
    # One URL, no domain to compete with — the resolver returns
    # this URL (tier 3 public_ip for a 127.0.0.1 visitor, since
    # loopback is excluded from local networks).
    page.locator("#f-url .url-line input").nth(0).fill("http://203.0.113.5:8989")
    page.click("#appForm button[type=submit]")
    expect(page.locator("#formMsg")).to_contain_text("Saved")
    page.click("#cancelBtn")

    # Visit /app and inspect the Open button's href. The list
    # endpoint now resolves URLs server-side, so the href is
    # the resolved URL — not "#".
    open_btn = page.locator("#list .app-row a.btn").first
    href = open_btn.get_attribute("href")
    assert href and href != "#", f"Open button should have a real URL, got {href!r}"
    assert href == "http://203.0.113.5:8989"


@pytest.mark.e2e
def test_login_wrong_then_correct(page, base_url):
    _setup_login(page, base_url, "secret")
    # drop the session cookie to simulate a logged-out visitor
    page.context.clear_cookies()

    page.goto(f"{base_url}/login")
    expect(page.locator("#title")).to_have_text("Login")
    page.fill("#pw", "wrong")
    page.click("#form button[type=submit]")
    expect(page.locator("#msg")).to_contain_text("Wrong password")

    page.fill("#pw", "secret")
    page.click("#form button[type=submit]")
    page.wait_for_url(f"{base_url}/")


@pytest.mark.e2e
def test_guest_cannot_edit(page, base_url):
    """A logged-out visitor sees the app list read-only with no add/edit controls."""
    # create an app out-of-band via the API (as admin)
    import requests
    s = requests.Session()
    s.post(f"{base_url}/api/auth/login", json={"password": "g"})
    s.post(f"{base_url}/api/apps", json={"title": "GuestVisible", "url": base_url})

    page.goto(f"{base_url}/app")
    expect(page.locator("#list")).to_contain_text("GuestVisible")
    expect(page.locator("#addBtn")).to_be_hidden()
    expect(page.locator("#pingBtn")).to_be_hidden()
    expect(page.locator(".banner")).to_contain_text("guest")


# ---- network scan page ----

@pytest.mark.e2e
def test_scan_tab_renders_and_lists_networks(page, base_url):
    """The Network Scan tab is reachable from /settings, the network
    dropdown populates from /api/networks/local, and the ports field
    has the common preset pre-filled."""
    _setup_login(page, base_url)
    page.goto(f"{base_url}/settings")
    # The Scan tab button is present.
    expect(page.locator('button[data-tab="scan"]')).to_be_visible()
    page.click('button[data-tab="scan"]')
    # The scan panel is now visible; the other tabs are not.
    expect(page.locator('section[data-tab="scan"]')).to_be_visible()
    expect(page.locator('section[data-tab="general"]')).to_be_hidden()
    # The ports field has a sensible default. (We don't pin the exact
    # string — only that it has at least one port and a couple of
    # common ones.)
    ports = page.locator("#scan-ports").input_value()
    assert "80" in ports and "443" in ports
    # The target dropdown has at least the Custom… option (and
    # ideally one or more detected networks). The literal sentinel
    # value ("__custom__") is internal — the option's visible text
    # is "Custom…".
    options = page.locator("#scan-target option").all_inner_texts()
    assert any("Custom" in o for o in options), options
    assert "__custom__" not in " ".join(options), options
    # The protocol selector defaults to "both" (try http first,
    # then https on failure).
    expect(page.locator("#scan-scheme")).to_have_value("both")
    scheme_opts = page.locator("#scan-scheme option").all_inner_texts()
    assert any("Both" in o for o in scheme_opts)
    assert any("HTTP only" in o for o in scheme_opts)
    assert any("HTTPS only" in o for o in scheme_opts)


@pytest.mark.e2e
def test_scan_custom_range_input_accepted(page, base_url):
    """Typing an explicit IP range into the custom input is accepted by
    the Start button (i.e. doesn't reject the format client-side)."""
    _setup_login(page, base_url)
    page.goto(f"{base_url}/settings")
    page.click('button[data-tab="scan"]')
    # The custom input is always visible; just type a tiny range.
    page.select_option("#scan-target", "__custom__")
    page.fill("#scan-cidr", "127.0.0.1-127.0.0.1")
    # The Start button is enabled and doesn't show a validation error.
    expect(page.locator("#scan-start")).to_be_enabled()
    # Clicking it should kick off the scan (the expand endpoint will
    # reject 127.0.0.0/24 as loopback, so we expect a clean error
    # message — not a JS exception).
    page.click("#scan-start")
    expect(page.locator("#scan-msg")).to_contain_text("reserved_range")


@pytest.mark.e2e
def test_scan_starts_and_completes_with_no_hits(page, base_url):
    """A real scan run completes and shows the empty state when the
    target is not loopback and has no services.

    We use a /32 of a non-loopback link-local address (169.254.0.1)
    which the expand endpoint accepts (it's not in the loopback /
    multicast reject list, only 169.254.0.0/16 ranges get the
    link_local reason). The browser will then time out trying to
    reach it, giving us a clean 0-hits scan that exercises the full
    probe loop and the empty state UI."""
    _setup_login(page, base_url)
    page.goto(f"{base_url}/settings")
    page.click('button[data-tab="scan"]')
    # Custom target = a single address that's not loopback. The
    # browser probe will time out, so the scan finishes with no hits
    # but the UI is fully exercised.
    page.select_option("#scan-target", "__custom__")
    page.fill("#scan-cidr", "192.0.2.1/32")
    page.click("#scan-start")
    # Wait for the scan to complete. The progress label switches
    # from "Probing..." to "Done." once the loop exits. We use a
    # generous timeout because of the 1.5s per-probe timeout.
    expect(page.locator("#scan-progress-label")).to_contain_text("Done.", timeout=10_000)
    # The empty state appears since there are no hits.
    expect(page.locator(".scan-empty")).to_be_visible()