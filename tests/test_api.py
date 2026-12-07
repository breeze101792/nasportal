"""Backend API tests via Flask's in-process test client (no browser).

Covers: auth/setup flow, app CRUD + ping + scrape (mocked), settings validation,
config seeding, atomic storage, and the fail-closed corrupt-auth behaviour."""
import json

import pytest

from conftest import login
from services.networks import is_translatable


# ---- auth ----
def test_auth_check_setup_mode(client):
    r = client.get("/api/auth/check")
    assert r.status_code == 200
    assert r.get_json() == {"authed": False, "setup_required": True}


def test_login_sets_password_and_auths(client):
    assert client.post("/api/apps", json={"title": "t", "url": "https://x"}).status_code == 401
    login(client, "secret")
    assert client.get("/api/auth/check").get_json() == {"authed": True, "setup_required": False}


def test_login_wrong_password_after_setup(client):
    login(client, "secret")
    client.post("/api/auth/logout")
    r = client.post("/api/auth/login", json={"password": "wrong"})
    assert r.status_code == 401
    assert r.get_json()["error"] == "invalid_password"


def test_password_change_requires_current(client):
    login(client, "secret")
    # wrong current
    assert client.put("/api/auth/password", json={"current_password": "nope", "new_password": "n"}).status_code == 401
    # correct
    assert client.put("/api/auth/password", json={"current_password": "secret", "new_password": "new"}).status_code == 200
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"password": "new"}).status_code == 200
    assert client.post("/api/auth/login", json={"password": "secret"}).status_code == 401


# ---- apps CRUD ----
def test_add_app_requires_auth(client):
    assert client.post("/api/apps", json={"title": "t", "url": "https://x"}).status_code == 401


def test_add_app_valid(client):
    login(client)
    r = client.post("/api/apps", json={"title": "Sonarr", "url": "http://nas:8989", "group": "Media", "icon": "http://nas:8989/favicon.ico"})
    assert r.status_code == 201
    app = r.get_json()
    assert app["id"] and app["order"] == 0 and app["group"] == "Media"


def test_add_app_missing_fields(client):
    login(client)
    assert client.post("/api/apps", json={"title": "t"}).status_code == 400
    assert client.post("/api/apps", json={"url": "https://x"}).status_code == 400


def test_add_app_rejects_bad_url_scheme(client):
    login(client)
    r = client.post("/api/apps", json={"title": "x", "url": "javascript:alert(1)"})
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_url_scheme"


def test_add_app_rejects_bad_icon_scheme(client):
    login(client)
    r = client.post("/api/apps", json={"title": "x", "url": "https://x", "icon": "javascript:alert(1)"})
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_icon"


def test_add_app_accepts_data_image_icon(client):
    login(client)
    r = client.post("/api/apps", json={"title": "x", "url": "https://x", "icon": "data:image/png;base64,AAAA"})
    assert r.status_code == 201


def test_update_and_delete_app(client):
    login(client)
    app = client.post("/api/apps", json={"title": "A", "url": "http://a"}).get_json()
    r = client.put(f"/api/apps/{app['id']}", json={"title": "A2", "url": "http://a2"})
    assert r.status_code == 200 and r.get_json()["title"] == "A2"
    # update to javascript url blocked
    assert client.put(f"/api/apps/{app['id']}", json={"url": "javascript:x"}).status_code == 400
    assert client.delete(f"/api/apps/{app['id']}").status_code == 200
    assert client.get("/api/apps").get_json()["apps"] == []


# ---- bulk operations ----
def _add_n(client, n, prefix="A"):
    return [client.post("/api/apps", json={"title": f"{prefix}{i}", "url": f"http://{prefix}{i}"}).get_json()
            for i in range(n)]


def test_bulk_delete_requires_auth(client):
    assert client.post("/api/apps/bulk/delete", json={"ids": ["x"]}).status_code == 401


def test_bulk_delete_apps(client):
    login(client)
    a, b, c = _add_n(client, 3)
    r = client.post("/api/apps/bulk/delete", json={"ids": [a["id"], c["id"]]})
    assert r.status_code == 200
    assert r.get_json() == {"deleted": 2, "missing": []}
    remaining = client.get("/api/apps").get_json()["apps"]
    assert [x["id"] for x in remaining] == [b["id"]]


def test_bulk_delete_reports_missing_ids(client):
    login(client)
    a = _add_n(client, 1)[0]
    r = client.post("/api/apps/bulk/delete", json={"ids": [a["id"], "does-not-exist"]})
    assert r.status_code == 200
    assert r.get_json()["deleted"] == 1
    assert r.get_json()["missing"] == ["does-not-exist"]


def test_bulk_delete_requires_ids(client):
    login(client)
    assert client.post("/api/apps/bulk/delete", json={}).status_code == 400
    assert client.post("/api/apps/bulk/delete", json={"ids": []}).status_code == 400
    assert client.post("/api/apps/bulk/delete", json={"ids": ["", ""]}).status_code == 400


def test_bulk_group_requires_auth(client):
    assert client.post("/api/apps/bulk/group", json={"ids": ["x"], "group": "g"}).status_code == 401


def test_bulk_group_apps(client):
    login(client)
    a, b, c = _add_n(client, 3)
    r = client.post("/api/apps/bulk/group", json={"ids": [a["id"], b["id"]], "group": "Media"})
    assert r.status_code == 200
    assert r.get_json() == {"updated": 2, "missing": []}
    by_id = {x["id"]: x for x in client.get("/api/apps").get_json()["apps"]}
    assert by_id[a["id"]]["group"] == "Media"
    assert by_id[b["id"]]["group"] == "Media"
    assert by_id[c["id"]]["group"] == ""  # untouched


def test_bulk_group_clears_with_empty(client):
    login(client)
    a = client.post("/api/apps", json={"title": "A", "url": "http://a", "group": "Media"}).get_json()
    r = client.post("/api/apps/bulk/group", json={"ids": [a["id"]], "group": "  "})
    assert r.status_code == 200
    assert client.get("/api/apps").get_json()["apps"][0]["group"] == ""


def test_bulk_group_rejects_too_long(client):
    login(client)
    a = _add_n(client, 1)[0]
    r = client.post("/api/apps/bulk/group", json={"ids": [a["id"]], "group": "x" * 101})
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_group"


def test_bulk_group_requires_ids(client):
    login(client)
    assert client.post("/api/apps/bulk/group", json={"group": "g"}).status_code == 400


def test_bulk_order_requires_auth(client):
    assert client.post("/api/apps/bulk/order", json={"items": [{"id": "x", "order": 0}]}).status_code == 401


def test_bulk_order_apps(client):
    login(client)
    a, b, c = _add_n(client, 3)
    # Each add gets the next sequential order: a=0, b=1, c=2. Reverse them.
    items = [{"id": a["id"], "order": 2}, {"id": b["id"], "order": 1}, {"id": c["id"], "order": 0}]
    r = client.post("/api/apps/bulk/order", json={"items": items})
    assert r.status_code == 200
    body = r.get_json()
    assert body["updated"] == 3
    assert body["missing"] == []
    by_id = {x["id"]: x for x in client.get("/api/apps").get_json()["apps"]}
    assert by_id[a["id"]]["order"] == 2
    assert by_id[b["id"]]["order"] == 1
    assert by_id[c["id"]]["order"] == 0


def test_bulk_order_reports_missing_ids(client):
    login(client)
    r = client.post("/api/apps/bulk/order", json={
        "items": [{"id": "nope", "order": 0}, {"id": "also-nope", "order": 1}]
    })
    assert r.status_code == 200
    body = r.get_json()
    assert body["updated"] == 0
    assert set(body["missing"]) == {"nope", "also-nope"}


def test_bulk_order_rejects_bad_input(client):
    login(client)
    # No items at all
    assert client.post("/api/apps/bulk/order", json={}).status_code == 400
    # Empty list
    assert client.post("/api/apps/bulk/order", json={"items": []}).status_code == 400
    # Non-int order
    r = client.post("/api/apps/bulk/order", json={"items": [{"id": "x", "order": "bad"}]})
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_order"
    # Empty id
    r = client.post("/api/apps/bulk/order", json={"items": [{"id": "", "order": 0}]})
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_id"
    # Non-dict item
    r = client.post("/api/apps/bulk/order", json={"items": ["nope"]})
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_item"


def test_list_apps_public(client):
    login(client)
    client.post("/api/apps", json={"title": "P", "url": "http://p"})
    client.post("/api/auth/logout")
    # guests can still list
    r = client.get("/api/apps")
    assert r.status_code == 200 and len(r.get_json()["apps"]) == 1


def test_list_apps_includes_resolved_url(client, monkeypatch):
    """``GET /api/apps`` applies the same 4-tier URL priority as
    ``/api/apps/resolved`` so the /app management view's Open
    button (which reads ``a.url``) points at the URL the current
    visitor would actually use, not the first raw entry in the
    URL list. The ``resolved`` field is also included so the
    frontend can show the kind badge (when the debug toggle is on)
    on /app too, not just on the portal home."""
    monkeypatch.setattr("services.networks.get_local_networks", lambda: [])
    login(client)
    client.post("/api/apps", json={
        "title": "Sonarr",
        "urls": [
            "https://sonarr.example.com",  # domain
            "http://203.0.113.5:8989",  # public IP
        ],
    })
    r = client.get("/api/apps", environ_overrides={"REMOTE_ADDR": "198.51.100.5"})
    apps = r.get_json()["apps"]
    assert len(apps) == 1
    # Tier 2 (domain) wins over tier 3 (public_ip) regardless of
    # list order, so ``url`` is the domain — not the first URL in
    # the raw list, which would have been the domain anyway, but
    # the test below exercises a list where the order matters.
    assert apps[0]["url"] == "https://sonarr.example.com"
    assert apps[0]["resolved"]["kind"] == "domain"

    # Reorder so the public IP is first in the list. The resolved
    # URL should still be the domain (tier priority beats list
    # order), and ``url`` should reflect that — not ``urls[0]``.
    app_id = apps[0]["id"]
    r = client.put(f"/api/apps/{app_id}", json={
        "urls": [
            "http://203.0.113.5:8989",  # public IP (now first)
            "https://sonarr.example.com",  # domain
        ],
    })
    r = client.get("/api/apps", environ_overrides={"REMOTE_ADDR": "198.51.100.5"})
    apps = r.get_json()["apps"]
    assert apps[0]["url"] == "https://sonarr.example.com"
    assert apps[0]["resolved"]["kind"] == "domain"
    assert apps[0]["urls"][0] == "http://203.0.113.5:8989"  # raw list unchanged


def test_list_apps_resolved_for_same_network_visitor(client, monkeypatch):
    """A visitor on the same network as one of the app's URLs
    sees that URL via /api/apps, even when a domain is listed
    first in the URL list. This is the core use-case: an admin
    on the LAN opens /app and clicks Open, expecting to reach
    the service over the LAN IP — not the public domain."""
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("10.31.0.0/16")])
    login(client)
    client.post("/api/apps", json={
        "title": "Sonarr",
        "urls": [
            "https://sonarr.example.com",  # domain (listed first)
            "http://10.31.1.9:8989",  # same-net IP
        ],
    })
    r = client.get("/api/apps", environ_overrides={"REMOTE_ADDR": "10.31.5.5"})
    apps = r.get_json()["apps"]
    # Tier 1 (same-net IP) wins, not the first URL in the list.
    assert apps[0]["url"] == "http://10.31.1.9:8989"
    assert apps[0]["resolved"]["kind"] == "network"


def test_list_apps_does_not_filter_untranslatable(client, monkeypatch):
    """The /api/apps endpoint (used by /app's management view)
    does NOT apply the show_untranslatable filter — the admin
    needs to see every app, including ones whose only URL is on
    a network the visitor can't reach. The resolved endpoint
    (/api/apps/resolved) is the one that honours the filter. We
    can't construct an is_translatable=False app through the
    public add route (it rejects empty-URL apps), but we can
    verify the contract: with show_untranslatable=False, an app
    whose only URL is a tunneled IP on a different network is
    still visible via /api/apps. (is_translatable returns True
    for any literal IP, so the filter wouldn't remove it anyway;
    this test pins the no-op behaviour so a future refactor
    doesn't quietly add filtering to /api/apps.)"""
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("10.31.0.0/16")])
    login(client)
    # App whose only URL is on a different network — admin should
    # still see it on /app.
    client.post("/api/apps", json={
        "title": "Tunneled",
        "urls": ["http://192.168.99.99:9000"],
    })
    # Both endpoints return the same set of apps; no filtering on
    # the admin path regardless of the show_untranslatable toggle.
    r_all = client.get("/api/apps",
                       environ_overrides={"REMOTE_ADDR": "10.31.5.5"})
    r_resolved = client.get("/api/apps/resolved",
                            environ_overrides={"REMOTE_ADDR": "10.31.5.5"})
    titles_all = {a["title"] for a in r_all.get_json()["apps"]}
    titles_resolved = {a["title"] for a in r_resolved.get_json()["apps"]}
    assert "Tunneled" in titles_all
    assert "Tunneled" in titles_resolved


# ---- ping + scrape ----
def test_ping_requires_auth(client):
    assert client.post("/api/apps/ping", json={}).status_code == 401


def test_ping_mocked(client, monkeypatch):
    login(client)
    client.post("/api/apps", json={"title": "A", "url": "http://a"})
    client.post("/api/apps", json={"title": "B", "url": "http://b"})
    monkeypatch.setattr("routes.apps.ping_url", lambda url: {"online": True, "status": 200, "latency_ms": 9})
    r = client.post("/api/apps/ping", json={})
    res = r.get_json()["results"]
    assert len(res) == 2 and all(v["online"] for v in res.values())


def test_ping_subset_by_ids(client, monkeypatch):
    login(client)
    a = client.post("/api/apps", json={"title": "A", "url": "http://a"}).get_json()
    client.post("/api/apps", json={"title": "B", "url": "http://b"}).get_json()
    monkeypatch.setattr("routes.apps.ping_url", lambda url: {"online": False, "status": None, "latency_ms": 1})
    res = client.post("/api/apps/ping", json={"ids": [a["id"]]}).get_json()["results"]
    assert list(res.keys()) == [a["id"]]


def test_scrape_requires_auth(client):
    assert client.post("/api/scrape", json={"url": "https://x"}).status_code == 401


def test_scrape_mocked(client, monkeypatch):
    login(client)
    monkeypatch.setattr("routes.apps.scrape_url",
                        lambda url: {"title": "T", "description": "D", "favicon": "F", "url": url})
    r = client.post("/api/scrape", json={"url": "example.com"})
    assert r.status_code == 200
    assert r.get_json() == {"title": "T", "description": "D", "favicon": "F", "url": "example.com"}


def test_scrape_missing_url(client):
    login(client)
    assert client.post("/api/scrape", json={}).status_code == 400


# ---- icon field on add/update (no server-side auto-fetch) ----
# Icon resolution is browser-side: the per-app render-time probe
# (frontend/js/api.js → resolveApp → favicon.ico on the app itself)
# is how a missing icon becomes a real image. The server stores
# whatever the admin submitted in the icon field and never fills it in
# from a scrape, because:
#   * clearing the icon and saving would mysteriously refill it
#   * the admin on a network that can't reach the app would never
#     benefit from a server-side scrape (the browser would fail to
#     load the result anyway)
#   * per-visitor resolution (different IPs see different icons) is
#     browser-side anyway, so a stored value would mislead

def test_add_app_does_not_auto_fetch_icon_when_blank(client, monkeypatch):
    """An add with no icon must store icon="" — the scraper is NOT called.
    The browser probe is what fills in the icon at render time."""
    login(client)
    called = {"n": 0}
    def fake_scrape(url):
        called["n"] += 1
        return {"title": "Sonarr", "description": "D",
                "favicon": "https://sonarr.example/favicon.ico", "url": url}
    monkeypatch.setattr("routes.apps.scrape_url", fake_scrape)
    r = client.post("/api/apps", json={"title": "Sonarr", "urls": "https://sonarr.example"})
    assert r.status_code == 201
    assert r.get_json()["icon"] == ""
    assert called["n"] == 0  # server must not have scraped anything


def test_add_app_keeps_explicit_icon(client, monkeypatch):
    """If the admin set an icon, the scraper must not overwrite it."""
    login(client)
    called = {"n": 0}
    def fake_scrape(url):
        called["n"] += 1
        return {"title": "", "description": "", "favicon": "AUTOFETCH", "url": url}
    monkeypatch.setattr("routes.apps.scrape_url", fake_scrape)
    r = client.post("/api/apps", json={"title": "Sonarr", "urls": "https://sonarr.example",
                                       "icon": "https://i.example/logo.png"})
    assert r.status_code == 201
    assert r.get_json()["icon"] == "https://i.example/logo.png"
    assert called["n"] == 0  # not called when an icon was supplied


def test_add_app_rejects_hostile_icon(client):
    """A submitted icon URL that fails _valid_icon is rejected up front,
    so a javascript: link can never be stored — even though we no longer
    auto-fetch, an admin pasting a hostile URL is still the SSRF/XSS
    vector we have to defend against."""
    login(client)
    r = client.post("/api/apps", json={"title": "X", "urls": "https://x.example",
                                       "icon": "javascript:alert(1)"})
    assert r.status_code == 400
    assert r.get_json()["error"] == "invalid_icon"


def test_update_app_keeps_icon_cleared_when_cleared(client, monkeypatch):
    """On update, explicitly clearing the icon (icon: "") must leave it
    cleared. The previous design re-scraped the URL on clear; that
    behavior is gone — browser-side resolution handles the empty case."""
    login(client)
    r = client.post("/api/apps", json={"title": "X", "urls": "https://x.example",
                                       "icon": "https://old.example/icon.png"})
    aid = r.get_json()["id"]
    called = {"n": 0}
    def fake_scrape(url):
        called["n"] += 1
        return {"title": "", "description": "",
                "favicon": "https://x.example/favicon.ico", "url": url}
    monkeypatch.setattr("routes.apps.scrape_url", fake_scrape)
    r = client.put(f"/api/apps/{aid}", json={"icon": ""})
    assert r.status_code == 200
    assert r.get_json()["icon"] == ""
    assert called["n"] == 0  # no scrape on clear


def test_update_app_preserves_icon_when_absent(client, monkeypatch):
    """If the update payload doesn't include icon at all, the existing
    icon is left alone (no scrape)."""
    login(client)
    r = client.post("/api/apps", json={"title": "X", "urls": "https://x.example",
                                       "icon": "https://i.example/icon.png"})
    aid = r.get_json()["id"]
    called = {"n": 0}
    def fake_scrape(url):
        called["n"] += 1
        return {"title": "", "description": "", "favicon": "AUTO", "url": url}
    monkeypatch.setattr("routes.apps.scrape_url", fake_scrape)
    # No icon field in the update payload.
    r = client.put(f"/api/apps/{aid}", json={"title": "Y"})
    assert r.status_code == 200
    assert r.get_json()["icon"] == "https://i.example/icon.png"
    assert called["n"] == 0


# ---- settings ----
def test_settings_seeded_defaults(client):
    d = client.get("/api/settings").get_json()
    assert d["portal_title"] == "My NAS"
    assert [e["name"] for e in d["search_engines"]] == ["Google", "Bing", "DuckDuckGo", "SearXNG"]
    assert all("%s" in e["url"] for e in d["search_engines"])


def test_settings_theme_default_is_dark(client):
    assert client.get("/api/settings").get_json()["theme"] == "dark"


def test_settings_put_theme_requires_auth(client):
    assert client.put("/api/settings", json={"theme": "light"}).status_code == 401


def test_settings_put_theme(client):
    login(client)
    r = client.put("/api/settings", json={"theme": "light"})
    assert r.status_code == 200 and r.get_json()["theme"] == "light"
    # persisted
    assert client.get("/api/settings").get_json()["theme"] == "light"
    # system accepted
    assert client.put("/api/settings", json={"theme": "system"}).get_json()["theme"] == "system"
    # other fields are preserved when only theme is sent
    d = client.get("/api/settings").get_json()
    assert d["portal_title"] == "My NAS"


def test_settings_reject_invalid_theme(client):
    login(client)
    r = client.put("/api/settings", json={"theme": "neon"})
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_theme"


def test_settings_portal_width_default(client):
    assert client.get("/api/settings").get_json()["portal_width"] == 80


def test_settings_put_portal_width_requires_auth(client):
    assert client.put("/api/settings", json={"portal_width": 90}).status_code == 401


def test_settings_put_portal_width(client):
    login(client)
    r = client.put("/api/settings", json={"portal_width": 90})
    assert r.status_code == 200 and r.get_json()["portal_width"] == 90
    assert client.get("/api/settings").get_json()["portal_width"] == 90
    # floats are accepted and stored as int
    assert client.put("/api/settings", json={"portal_width": 75.0}).get_json()["portal_width"] == 75


@pytest.mark.parametrize("bad", [49, 101, 0, 200, "80", True, None])
def test_settings_reject_invalid_portal_width(client, bad):
    login(client)
    r = client.put("/api/settings", json={"portal_width": bad})
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_portal_width"


def test_settings_home_layout_default(client):
    assert client.get("/api/settings").get_json()["home_layout"] == "grouped"


def test_settings_put_home_layout_requires_auth(client):
    assert client.put("/api/settings", json={"home_layout": "flow"}).status_code == 401


def test_settings_put_home_layout(client):
    login(client)
    r = client.put("/api/settings", json={"home_layout": "flow"})
    assert r.status_code == 200 and r.get_json()["home_layout"] == "flow"
    assert client.get("/api/settings").get_json()["home_layout"] == "flow"


def test_settings_put_home_layout_compact(client):
    """``compact`` is a third valid home layout — same grid behavior as
    flow, but cards are sorted by (group, order) so same-group cards
    usually end up adjacent in a row, and the per-card group label
    makes the cluster visible."""
    login(client)
    r = client.put("/api/settings", json={"home_layout": "compact"})
    assert r.status_code == 200 and r.get_json()["home_layout"] == "compact"
    assert client.get("/api/settings").get_json()["home_layout"] == "compact"


def test_settings_reject_invalid_home_layout(client):
    login(client)
    r = client.put("/api/settings", json={"home_layout": "masonry"})
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_home_layout"


def test_settings_put_requires_auth(client):
    assert client.put("/api/settings", json={"portal_title": "X"}).status_code == 401


def test_settings_put_title(client):
    login(client)
    r = client.put("/api/settings", json={"portal_title": "My NAS", "wallpaper": "https://w/x.jpg"})
    assert r.status_code == 200 and r.get_json()["portal_title"] == "My NAS"


def test_settings_reject_engine_missing_placeholder(client):
    login(client)
    r = client.put("/api/settings", json={"search_engines": [{"id": "x", "name": "X", "url": "https://x.com"}]})
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_search_engines"


def test_settings_reject_engine_bad_scheme(client):
    login(client)
    r = client.put("/api/settings", json={"search_engines": [{"id": "x", "name": "X", "url": "javascript:alert(1)//%s"}]})
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_search_engines"


def test_settings_reject_default_engine_not_in_ids(client):
    login(client)
    assert client.put("/api/settings", json={"default_engine": "nonexistent"}).status_code == 400


def test_settings_reject_bad_title_type(client):
    login(client)
    assert client.put("/api/settings", json={"portal_title": 123}).status_code == 400


def test_settings_reject_wallpaper_too_long(client):
    login(client)
    assert client.put("/api/settings", json={"wallpaper": "x" * 4001}).status_code == 400


def test_settings_default_engine_must_match_when_engines_change(client):
    login(client)
    r = client.put("/api/settings", json={
        "search_engines": [{"id": "g", "name": "G", "url": "https://g.com/?q=%s"}],
        "default_engine": "google",  # no longer in the new engine list
    })
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_default_engine"


# ---- storage / config ----
def test_config_files_seeded(client, config_dir):
    client.get("/api/settings")
    client.get("/api/apps")
    assert (config_dir / "settings.json").exists()
    assert (config_dir / "apps.json").exists()


def test_settings_json_is_readable_pretty_json(client, config_dir):
    client.get("/api/settings")
    text = (config_dir / "settings.json").read_text()
    assert json.loads(text)["portal_title"] == "My NAS"  # valid JSON on disk


def test_secret_key_persisted(config_dir):
    import app as app_module
    app_module.create_app()
    assert (config_dir / "secret.json").exists()


def test_corrupt_auth_fails_closed(client, config_dir):
    """A corrupt auth.json must raise (500), not silently revert to setup mode
    (which would let anyone set a new password). The file must not be overwritten."""
    (config_dir / "auth.json").write_text("not json")
    r = client.get("/api/auth/check")
    assert r.status_code == 500
    assert (config_dir / "auth.json").read_text() == "not json"


def test_app_add_uses_cross_process_lock(client, config_dir):
    """Adding an app must take the fcntl lock (the .lock file appears), so
    concurrent edits across workers/threads can't clobber each other."""
    login(client)
    client.post("/api/apps", json={"title": "A", "url": "http://a"})
    assert (config_dir / "apps.json.lock").exists()
    assert len(client.get("/api/apps").get_json()["apps"]) == 1


# ---- network awareness: URL parser ----
def test_parse_endpoint_classifies_ip_as_network(client, monkeypatch):
    """A literal IPv4 on a detected local subnet becomes a network_ip."""
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("10.31.0.0/16")])
    r = client.post("/api/apps/parse", json={"url": "http://10.31.1.9:8989"})
    p = r.get_json()
    assert p["network_ip"] == "10.31.1.9"
    assert p["public_ip"] is None
    assert p["domain"] is None
    assert p["port"] == 8989
    assert p["scheme"] == "http"


def test_parse_endpoint_classifies_off_subnet_ip_as_public(client, monkeypatch):
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("10.31.0.0/16")])
    r = client.post("/api/apps/parse", json={"url": "https://203.0.113.5"})
    p = r.get_json()
    assert p["public_ip"] == "203.0.113.5"
    assert p["network_ip"] is None
    assert p["scheme"] == "https"


def test_parse_endpoint_classifies_hostname_as_domain(client, monkeypatch):
    monkeypatch.setattr("services.networks.get_local_networks", lambda: [])
    r = client.post("/api/apps/parse", json={"url": "https://sonarr.example.com/sonarr"})
    p = r.get_json()
    assert p["domain"] == "sonarr.example.com"
    assert p["public_ip"] is None
    assert p["network_ip"] is None
    assert p["path"] == "/sonarr"


def test_parse_endpoint_handles_bare_hostname(client):
    r = client.post("/api/apps/parse", json={"url": "nas.local"})
    p = r.get_json()
    assert p["domain"] == "nas.local"
    assert p["scheme"] == "http"  # default applied


def test_parse_endpoint_handles_empty_input(client):
    r = client.post("/api/apps/parse", json={"url": ""})
    p = r.get_json()
    assert p["host"] is None and p["network_ip"] is None


def test_parse_endpoint_accepts_multi_line(client, monkeypatch):
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("10.31.0.0/16")])
    r = client.post("/api/apps/parse", json={"urls": "http://10.31.1.9:8989\nhttps://sonarr.example.com"})
    out = r.get_json()
    assert len(out) == 2
    assert out[0]["network_ip"] == "10.31.1.9"
    assert out[1]["domain"] == "sonarr.example.com"


# ---- network awareness: apps add with structured URL ----
def test_add_app_with_urls_string(client, monkeypatch):
    """A multi-line 'urls' payload is stored verbatim as a list."""
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("10.31.0.0/16")])
    login(client)
    r = client.post("/api/apps", json={
        "title": "Sonarr",
        "urls": "http://10.31.1.9:8989\nhttps://sonarr.example.com/sonarr",
    })
    assert r.status_code == 201
    app = r.get_json()
    assert app["urls"] == [
        "http://10.31.1.9:8989",
        "https://sonarr.example.com/sonarr",
    ]


def test_add_app_with_urls_list(client, monkeypatch):
    """A list of URLs in the payload is stored as-is."""
    login(client)
    r = client.post("/api/apps", json={
        "title": "Sonarr",
        "urls": ["https://a.example.com/a", "https://b.example.com/b"],
    })
    assert r.status_code == 201
    assert r.get_json()["urls"] == [
        "https://a.example.com/a",
        "https://b.example.com/b",
    ]


def test_add_app_urls_deduped(client, monkeypatch):
    """Identical URLs across the input collapse to one entry."""
    login(client)
    r = client.post("/api/apps", json={
        "title": "Sonarr",
        "urls": "https://a.example.com\nhttps://a.example.com\nhttps://a.example.com/admin",
    })
    assert r.status_code == 201
    assert r.get_json()["urls"] == [
        "https://a.example.com",
        "https://a.example.com/admin",
    ]


def test_add_app_rejects_non_http_url(client):
    """Only http(s) URLs are accepted; javascript: and friends are rejected."""
    login(client)
    r = client.post("/api/apps", json={
        "title": "x",
        "urls": "javascript:alert(1)",
    })
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_url_scheme"


def test_add_app_preserves_per_url_path(client, monkeypatch):
    """Each URL keeps its OWN path — this is the whole point of the
    per-URL list. Two URLs on the same host with different paths
    don't collapse to one path."""
    login(client)
    r = client.post("/api/apps", json={
        "title": "Sonarr",
        "urls": "https://10.31.1.9/sonarr\nhttps://sonarr.example.com/sonarr",
    })
    assert r.status_code == 201
    app = r.get_json()
    assert app["urls"] == [
        "https://10.31.1.9/sonarr",
        "https://sonarr.example.com/sonarr",
    ]
    # The same path on both URLs is preserved verbatim (no normalization
    # would silently rewrite them).
    r = client.get("/api/apps/resolved")
    # Resolved URL is one of the entries — same path either way.
    out = r.get_json()["apps"][0]["url"]
    assert out.endswith("/sonarr")


def test_add_app_preserves_per_url_port_and_scheme(client, monkeypatch):
    """Two URLs on the same host with different ports keep both
    ports. The structured-shape collapse bug used to lose this."""
    login(client)
    r = client.post("/api/apps", json={
        "title": "Mix",
        "urls": "http://host.lan:80/a\nhttps://host.lan:8443/b",
    })
    assert r.status_code == 201
    assert r.get_json()["urls"] == [
        "http://host.lan:80/a",
        "https://host.lan:8443/b",
    ]


def test_add_app_root_path_kept(client, monkeypatch):
    """A bare-root ``/`` on a URL is kept verbatim — the user
    typed it that way, we don't silently rewrite. The resolver
    treats the bare-root URL the same as a no-path one when
    building the final href."""
    login(client)
    r = client.post("/api/apps", json={
        "title": "fn",
        "urls": "https://fn.shaowu.org/",
    })
    assert r.status_code == 201
    # The URL is stored verbatim with its trailing slash.
    assert r.get_json()["urls"] == ["https://fn.shaowu.org/"]
    # And the resolved URL is reachable: the trailing-slash form
    # works the same as no-slash for the browser.
    r = client.get("/api/apps/resolved")
    assert r.get_json()["apps"][0]["url"] == "https://fn.shaowu.org/"


def test_add_app_query_string_kept(client, monkeypatch):
    login(client)
    r = client.post("/api/apps", json={
        "title": "AriaNg",
        "urls": "http://10.31.1.9:50102/?foo=bar",
    })
    assert r.status_code == 201
    assert r.get_json()["urls"] == ["http://10.31.1.9:50102/?foo=bar"]


def test_add_app_backward_compat_network_ips_only(client, monkeypatch):
    """An old-shape payload (no ``urls``) still saves by collapsing
    the structured fields into a URL list."""
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("10.31.0.0/16")])
    login(client)
    r = client.post("/api/apps", json={
        "title": "Old",
        "network_ips": ["10.31.1.9"],
        "domain": "old.example.com",
        "port": 8989,
        "scheme": "https",
    })
    assert r.status_code == 201
    urls = r.get_json()["urls"]
    # The structured fields all share scheme+port, so the synthesized
    # URLs share them too. The data-loss is the documented trade-off.
    assert urls == [
        "https://10.31.1.9:8989",
        "https://old.example.com:8989",
    ]


def test_add_app_backward_compat_legacy_url_field(client):
    """An old-style {'url': '...'} payload with no other structured
    data is still accepted (collapsed to a single-item list)."""
    login(client)
    r = client.post("/api/apps", json={"title": "Old", "url": "https://legacy.example.com"})
    assert r.status_code == 201
    assert r.get_json()["urls"] == ["https://legacy.example.com"]


def test_add_app_legacy_url_alone_uses_url_field(client, monkeypatch):
    """If only the legacy ``url`` is given AND no structured fields,
    the URL is the single canonical entry."""
    monkeypatch.setattr("services.networks.get_local_networks", lambda: [])
    login(client)
    r = client.post("/api/apps", json={"title": "T", "urls": "https://a.example.com"})
    assert r.status_code == 201
    app = r.get_json()
    assert app["urls"] == ["https://a.example.com"]


def test_update_app_replaces_urls(client, monkeypatch):
    """Updating an app with a new ``urls`` payload fully replaces
    the URL list."""
    login(client)
    app = client.post("/api/apps", json={
        "title": "T", "urls": "https://a.example.com",
    }).get_json()
    r = client.put(f"/api/apps/{app['id']}", json={
        "title": "T2",
        "urls": ["https://b.example.com", "https://c.example.com"],
    })
    assert r.status_code == 200
    out = r.get_json()
    assert out["title"] == "T2"
    assert out["urls"] == ["https://b.example.com", "https://c.example.com"]


# ---- network awareness: resolved endpoint ----
def test_resolved_tier1_same_network_ip(client, monkeypatch):
    """Tier 1: a URL whose host is a literal IP on the user's
    network wins."""
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("10.31.0.0/16")])
    login(client)
    client.post("/api/apps", json={
        "title": "Sonarr",
        "urls": [
            "https://10.31.1.9:8989/sonarr",
            "https://192.168.1.50:8989/sonarr",
            "https://sonarr.example.com/sonarr",
        ],
    })
    r = client.get("/api/apps/resolved", environ_overrides={"REMOTE_ADDR": "10.31.5.5"})
    apps = r.get_json()["apps"]
    assert apps[0]["url"] == "https://10.31.1.9:8989/sonarr"
    assert apps[0]["resolved"]["kind"] == "network"


def test_resolved_alternate_offers_domain_for_lan_primary(client, monkeypatch):
    """show_alternate_url: an on-LAN visitor keeps the LAN IP as the
    primary URL and gets the public domain as ``alternate`` — the
    domain is the address that works once they leave the LAN."""
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("10.31.0.0/16")])
    login(client)
    client.post("/api/apps", json={
        "title": "Sonarr",
        "urls": ["https://10.31.1.9:8989", "https://sonarr.example.com"],
    })
    # Off by default: no alternate in the payload at all.
    r = client.get("/api/apps/resolved", environ_overrides={"REMOTE_ADDR": "10.31.5.5"})
    app = r.get_json()["apps"][0]
    assert app["resolved"]["kind"] == "network"
    assert "alternate" not in app

    client.put("/api/settings", json={"show_alternate_url": True})
    r = client.get("/api/apps/resolved", environ_overrides={"REMOTE_ADDR": "10.31.5.5"})
    app = r.get_json()["apps"][0]
    assert app["url"] == "https://10.31.1.9:8989"
    assert app["alternate"]["url"] == "https://sonarr.example.com"
    assert app["alternate"]["kind"] == "domain"


def test_resolved_overlay_network_wins_over_domain(client, monkeypatch):
    """Two LANs — the real one and a ZeroTier overlay. Opening the portal
    on the overlay address proves the visitor is on that overlay, so the
    app's overlay URL wins over the public domain even from another /24
    of the same overlay (the detected /16 mask is kept, not shrunk to a
    guessed /24). The domain stays available as the secondary link."""
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("192.168.1.0/24"),
                                 ipaddress.IPv4Network("10.147.0.0/16")])
    login(client)
    client.post("/api/apps", json={
        "title": "Sonarr",
        "urls": ["http://192.168.1.10:8989",
                 "http://10.147.18.20:8989",
                 "https://nas.example.com"],
    })
    client.put("/api/settings", json={"show_alternate_url": True})
    # Reached the portal on its ZeroTier address, through a proxy.
    r = client.get("/api/apps/resolved", environ_overrides={
        "REMOTE_ADDR": "127.0.0.1",
        "HTTP_HOST": "10.147.17.5:8000",
    })
    app = r.get_json()["apps"][0]
    assert app["resolved"]["kind"] == "network"
    assert app["url"] == "http://10.147.18.20:8989"
    assert app["alternate"]["url"] == "https://nas.example.com"


def test_resolved_no_alternate_when_lan_is_unreachable(client, monkeypatch):
    """A LAN URL the visitor is not on is never offered — not as the
    card's URL and not as the secondary link. A link that cannot work
    must not be shown."""
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("10.31.0.0/16")])
    login(client)
    client.post("/api/apps", json={
        "title": "Sonarr",
        "urls": ["http://10.31.1.9:8989", "https://nas.example.com"],
    })
    client.put("/api/settings", json={"show_alternate_url": True})
    r = client.get("/api/apps/resolved", environ_overrides={"REMOTE_ADDR": "203.0.113.7"})
    app = r.get_json()["apps"][0]
    assert app["url"] == "https://nas.example.com"
    assert "alternate" not in app


def test_resolved_alternate_absent_without_lan_or_domain(client, monkeypatch):
    """No alternate when the app has only one side of the pair (a
    domain alone, a LAN IP alone) or when the primary is a public IP."""
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("10.31.0.0/16")])
    login(client)
    client.post("/api/apps", json={"title": "DomainOnly", "urls": ["https://d.example.com"]})
    client.post("/api/apps", json={"title": "LanOnly", "urls": ["http://10.31.1.9:8080"]})
    client.post("/api/apps", json={"title": "PublicOnly", "urls": ["http://203.0.113.5:8080"]})
    client.put("/api/settings", json={"show_alternate_url": True})
    r = client.get("/api/apps/resolved", environ_overrides={"REMOTE_ADDR": "203.0.113.7"})
    apps = r.get_json()["apps"]
    assert len(apps) == 3  # every app still listed, none filtered
    for a in apps:
        assert "alternate" not in a, a["title"]


def test_resolved_uses_portal_host_as_lan_evidence(client, monkeypatch):
    """A visitor who reached the portal on a private IPv4 is treated as
    being on that LAN, even when the source address is a proxy — the
    resolver then picks the app's URL on the same /24 over the domain."""
    monkeypatch.setattr("services.networks.get_local_networks", lambda: [])
    login(client)
    client.post("/api/apps", json={
        "title": "Sonarr",
        "urls": ["http://192.168.1.50:8989", "https://nas.example.com"],
    })
    r = client.get("/api/apps/resolved", environ_overrides={
        "REMOTE_ADDR": "127.0.0.1",
        "HTTP_HOST": "192.168.1.50:8000",
    })
    app = r.get_json()["apps"][0]
    assert app["resolved"]["kind"] == "network"
    assert app["url"] == "http://192.168.1.50:8989"
    # The raw source address is still what the endpoint reports.
    assert r.get_json()["user_ip"] == "127.0.0.1"


def test_resolved_ignores_public_portal_host(client, monkeypatch):
    """A public address or a hostname in the Host header proves nothing
    about the visitor's LAN — the domain stays the click target."""
    monkeypatch.setattr("services.networks.get_local_networks", lambda: [])
    login(client)
    client.post("/api/apps", json={
        "title": "Sonarr",
        "urls": ["http://192.168.1.50:8989", "https://nas.example.com"],
    })
    for host in ("203.0.113.9:8000", "nas.example.com"):
        r = client.get("/api/apps/resolved", environ_overrides={
            "REMOTE_ADDR": "203.0.113.7", "HTTP_HOST": host})
        app = r.get_json()["apps"][0]
        assert app["resolved"]["kind"] == "domain", host
        assert app["url"] == "https://nas.example.com", host


def test_visitor_networks_and_address_from_host(client):
    """Unit-level: the portal's own private IPv4 becomes the visitor's
    address and contributes its /24, once."""
    import ipaddress
    from services.networks import visitor_address, visitor_networks

    assert visitor_address("192.168.1.50:8000", "127.0.0.1") == "192.168.1.50"
    assert visitor_address("nas.example.com", "203.0.113.7") == "203.0.113.7"
    assert visitor_address("203.0.113.9:8000", "203.0.113.7") == "203.0.113.7"

    nets = visitor_networks("192.168.1.50:8000")
    assert ipaddress.IPv4Network("192.168.1.0/24") in nets
    # The detected interfaces are still included, and the derived
    # network is not duplicated.
    assert nets.count(ipaddress.IPv4Network("192.168.1.0/24")) == 1


def test_resolved_tier2_translation(client, monkeypatch):
    """Tier 2: a public IP with a translation entry landing on the
    user's network is preferred over the public domain."""
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("192.168.0.0/16")])
    login(client)
    client.post("/api/apps", json={
        "title": "Sonarr",
        "urls": ["https://10.31.1.9:8989"],  # not on user's network
    })
    client.put("/api/settings", json={"ip_translation": {"10.31.1.9": "192.168.1.50"}})
    r = client.get("/api/apps/resolved", environ_overrides={"REMOTE_ADDR": "192.168.1.10"})
    apps = r.get_json()["apps"]
    assert apps[0]["url"] == "https://192.168.1.50:8989"
    assert apps[0]["resolved"]["kind"] == "translated"


def test_resolved_tier2_translation_for_server_local_ip(client, monkeypatch):
    """Regression: a host IP that the server parses as ``network_ip``
    (because it lives on a server-local subnet) but that is NOT on
    the user's network must still be translated via the
    ``ip_translation`` table. Previously tier 2 only fired for
    ``public_ip`` entries, so a server on two interfaces (e.g. one
    on 10.31.0.0/16 and one on 172.23.0.0/16) would never translate
    apps at 10.31.x.x for users on 172.23.x.x — they'd just get the
    unreachable 10.31.x.x URL via tier 4 (``other_network``)."""
    import ipaddress
    monkeypatch.setattr(
        "services.networks.get_local_networks",
        lambda: [ipaddress.IPv4Network("10.31.0.0/16"),
                 ipaddress.IPv4Network("172.23.0.0/16")],
    )
    login(client)
    client.post("/api/apps", json={
        "title": "TRUENAS",
        "urls": ["http://10.31.1.9:8989/"],
    })
    client.put("/api/settings", json={"ip_translation": {"10.31.1.9": "172.23.1.9"}})
    r = client.get("/api/apps/resolved", environ_overrides={"REMOTE_ADDR": "172.23.3.13"})
    apps = r.get_json()["apps"]
    # The translated IP must win, not the raw 10.31.1.9 (which the
    # user on 172.23.3.13 can't reach).
    assert apps[0]["url"] == "http://172.23.1.9:8989/"
    assert apps[0]["resolved"]["kind"] == "translated"


def test_is_translatable_with_translation_for_server_local_ip(client, monkeypatch):
    """The same regression for ``is_translatable``: the show_untranslatable
    filter must consider a translation entry for a server-local IP as
    'reachable' for users on a different network."""
    import ipaddress
    monkeypatch.setattr(
        "services.networks.get_local_networks",
        lambda: [ipaddress.IPv4Network("10.31.0.0/16"),
                 ipaddress.IPv4Network("172.23.0.0/16")],
    )
    login(client)
    client.put("/api/settings", json={"ip_translation": {"10.31.1.9": "172.23.1.9"}})
    app = {"urls": ["http://10.31.1.9:8989/"]}
    assert is_translatable(app, "172.23.3.13",
                           {"10.31.1.9": "172.23.1.9"}) is True


def test_resolved_tier4_other_network(client, monkeypatch):
    """Tier 4 (other_network): the app's only IP lives on a local
    network the visitor is NOT on. The resolver surfaces it as
    ``other_network`` (an IP-on-a-different-subnet) so the admin
    knows the URL is reachable only through whatever tunnel bridges
    the two networks. This is the last IP-bearing tier — it sits
    below domain (tier 2) and public_ip (tier 3)."""
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("10.31.0.0/16"),
                                 ipaddress.IPv4Network("192.168.1.0/24")])
    login(client)
    # Visitor is on 192.168.1.x, the app's only IP is on 10.31.x.x.
    # No domain, no public IP. So tier 4 wins.
    client.post("/api/apps", json={
        "title": "Tunneled",
        "urls": ["http://10.31.1.9:8989"],
    })
    r = client.get("/api/apps/resolved",
                   environ_overrides={"REMOTE_ADDR": "192.168.1.50"})
    apps = r.get_json()["apps"]
    assert apps[0]["url"] == "http://10.31.1.9:8989"
    assert apps[0]["resolved"]["kind"] == "other_network"

    # Domain (tier 2) beats other_network (tier 4) — the resolver
    # prefers the reachable domain over the tunneled IP.
    client.post("/api/apps", json={
        "title": "Reachable",
        "urls": [
            "http://10.31.1.9:8989",
            "https://reachable.example.com",
        ],
    })
    r = client.get("/api/apps/resolved",
                   environ_overrides={"REMOTE_ADDR": "192.168.1.50"})
    apps = r.get_json()["apps"]
    titles = {a["title"]: a for a in apps}
    assert titles["Reachable"]["resolved"]["kind"] == "domain"


def test_resolved_tier2_domain_beats_public_ip(client, monkeypatch):
    """Tier 2 (domain) beats tier 3 (public_ip) for an off-network
    visitor. The resolver's fixed priority is: same-net IP > domain
    > public IP > other-net IP. Even when the public IP is listed
    first in the URL list, the domain wins."""
    monkeypatch.setattr("services.networks.get_local_networks", lambda: [])
    login(client)
    # List order: public IP first, then domain. Resolver still picks
    # the domain (tier 2) because tier priority beats list order.
    client.post("/api/apps", json={
        "title": "Sonarr",
        "urls": [
            "http://10.31.1.9:8989",  # public_ip (no local networks)
            "https://sonarr.example.com",  # domain
        ],
    })
    # Same shape with the domain listed first — still the domain wins.
    client.post("/api/apps", json={
        "title": "Radarr",
        "urls": [
            "https://radarr.example.com",  # domain
            "http://10.31.1.10:7878",  # public_ip
        ],
    })
    r = client.get("/api/apps/resolved", environ_overrides={"REMOTE_ADDR": "203.0.113.5"})
    apps = r.get_json()["apps"]
    by_title = {a["title"]: a for a in apps}
    # Both apps should resolve to their domain, regardless of list order.
    assert by_title["Sonarr"]["url"] == "https://sonarr.example.com"
    assert by_title["Sonarr"]["resolved"]["kind"] == "domain"
    assert by_title["Radarr"]["url"] == "https://radarr.example.com"
    assert by_title["Radarr"]["resolved"]["kind"] == "domain"


def test_resolved_tier3_public_ip(client, monkeypatch):
    """Tier 3 (public_ip): when no same-net IP and no domain exist,
    a public IP (an IPv4 on no detected local network) is the
    winner."""
    monkeypatch.setattr("services.networks.get_local_networks", lambda: [])
    login(client)
    client.post("/api/apps", json={
        "title": "X",
        "urls": ["http://203.0.113.5:8080"],
    })
    r = client.get("/api/apps/resolved", environ_overrides={"REMOTE_ADDR": "198.51.100.5"})
    apps = r.get_json()["apps"]
    assert apps[0]["url"] == "http://203.0.113.5:8080"
    assert apps[0]["resolved"]["kind"] == "public_ip"


def test_resolved_filters_untranslatable_when_disabled(client, monkeypatch):
    """show_untranslatable=false hides apps with no usable URLs.

    The store-level guard rejects saving an app with no URLs, so we
    exercise the filter by directly inserting a no-URL app into
    apps.json (simulating a future data shape, e.g. an app being
    re-edited and ending up with no URLs in transition)."""
    monkeypatch.setattr("services.networks.get_local_networks", lambda: [])
    login(client)
    client.post("/api/apps", json={
        "title": "PublicOnly", "urls": ["https://public.example.com"],
    })
    # Inject an app with no usable URLs directly into the store.
    # This skips the add-route validation but goes through the same
    # resolved-endpoint code path the test wants to exercise.
    from storage import load_json, save_json, file_lock
    with file_lock("apps.json"):
        store = load_json("apps.json")
        store["apps"].append({
            "id": "test-no-urls",
            "title": "Empty",
            "urls": [],
        })
        save_json("apps.json", store)
    # Default: both visible.
    r = client.get("/api/apps/resolved", environ_overrides={"REMOTE_ADDR": "203.0.113.5"})
    titles = [a["title"] for a in r.get_json()["apps"]]
    assert set(titles) == {"Empty", "PublicOnly"}
    # Disabled: Empty is filtered (no usable URLs); PublicOnly
    # still has a domain so it stays.
    client.put("/api/settings", json={"show_untranslatable": False})
    r = client.get("/api/apps/resolved", environ_overrides={"REMOTE_ADDR": "203.0.113.5"})
    titles = [a["title"] for a in r.get_json()["apps"]]
    assert set(titles) == {"PublicOnly"}


def test_resolved_legacy_url_resolves_as_domain(client, monkeypatch):
    """An old-shape app with just a single ``url`` resolves its URL
    through the parser like any other host."""
    monkeypatch.setattr("services.networks.get_local_networks", lambda: [])
    login(client)
    client.post("/api/apps", json={"title": "Old", "url": "https://legacy.example.com/path"})
    r = client.get("/api/apps/resolved")
    apps = r.get_json()["apps"]
    assert apps[0]["url"] == "https://legacy.example.com/path"
    assert apps[0]["resolved"]["kind"] == "domain"


def test_resolved_url_list_ordering(client, monkeypatch):
    """Reorder the URL list, but the resolver's tier priority
    (same-net IP > domain > public IP > other-net IP) is fixed.
    So even when the public IP is listed first, the domain wins
    for an off-network visitor — tier priority beats list order.
    Ties within a tier (e.g. two domains) are broken by list order
    — that's the only place the URL order still matters."""
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks", lambda: [])
    login(client)
    # Order: domain first, public IP second.
    client.post("/api/apps", json={
        "title": "Sonarr",
        "urls": [
            "https://sonarr.example.com",
            "http://203.0.113.5:9999",
        ],
    })
    r = client.get("/api/apps/resolved", environ_overrides={"REMOTE_ADDR": "198.51.100.5"})
    apps = r.get_json()["apps"]
    # Tier 2 (domain) wins over tier 3 (public_ip) regardless of list order.
    assert apps[0]["url"] == "https://sonarr.example.com"
    assert apps[0]["resolved"]["kind"] == "domain"
    # Reorder: IP first, domain second. Tier priority still gives us domain.
    r = client.put(f"/api/apps/{apps[0]['id']}", json={
        "urls": [
            "http://203.0.113.5:9999",
            "https://sonarr.example.com",
        ],
    })
    r = client.get("/api/apps/resolved", environ_overrides={"REMOTE_ADDR": "198.51.100.5"})
    apps = r.get_json()["apps"]
    assert apps[0]["url"] == "https://sonarr.example.com"
    assert apps[0]["resolved"]["kind"] == "domain"


def test_resolved_priority_full_chain(client, monkeypatch):
    """End-to-end priority: one app with all four URL tiers
    (same-net IP, domain, public IP, other-net IP). The resolver
    should pick the right tier for each kind of visitor — same-net
    IP for a same-net visitor, domain for an off-network visitor
    with no overlap, public IP when no domain, other-net IP when
    no domain and no public IP. This locks in the full chain."""
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("10.31.0.0/16"),
                                 ipaddress.IPv4Network("192.168.1.0/24")])
    login(client)
    client.post("/api/apps", json={
        "title": "Multi",
        "urls": [
            # Index 0: same-net IP (10.31.x.x, matches server local nets).
            "http://10.31.1.9:8989",
            # Index 1: other-net IP (also local, but not the visitor's).
            "http://192.168.1.50:8989",
            # Index 2: public domain.
            "https://multi.example.com",
            # Index 3: public IP (routable IPv4 on no local network).
            "http://203.0.113.5:8989",
        ],
    })

    # Visitor on 10.31.x.x — tier 1 (same-net IP) wins.
    r = client.get("/api/apps/resolved",
                   environ_overrides={"REMOTE_ADDR": "10.31.5.5"})
    apps = r.get_json()["apps"]
    assert apps[0]["url"] == "http://10.31.1.9:8989"
    assert apps[0]["resolved"]["kind"] == "network"

    # Visitor on 192.168.1.x — tier 1 (same-net IP) wins, the OTHER
    # local-network IP is now the same-net one.
    r = client.get("/api/apps/resolved",
                   environ_overrides={"REMOTE_ADDR": "192.168.1.10"})
    apps = r.get_json()["apps"]
    assert apps[0]["url"] == "http://192.168.1.50:8989"
    assert apps[0]["resolved"]["kind"] == "network"

    # Visitor on a public IP — tier 2 (domain) wins.
    r = client.get("/api/apps/resolved",
                   environ_overrides={"REMOTE_ADDR": "198.51.100.5"})
    apps = r.get_json()["apps"]
    assert apps[0]["url"] == "https://multi.example.com"
    assert apps[0]["resolved"]["kind"] == "domain"

    # If the app has no domain, tier 3 (public_ip) wins for the
    # off-network visitor.
    client.post("/api/apps", json={
        "title": "NoDomain",
        "urls": [
            "http://10.31.1.9:8989",  # other-net
            "http://203.0.113.5:8989",  # public_ip
        ],
    })
    r = client.get("/api/apps/resolved",
                   environ_overrides={"REMOTE_ADDR": "198.51.100.5"})
    apps = r.get_json()["apps"]
    apps_by_title = {a["title"]: a for a in apps}
    assert apps_by_title["NoDomain"]["url"] == "http://203.0.113.5:8989"
    assert apps_by_title["NoDomain"]["resolved"]["kind"] == "public_ip"

    # If the app has only same-net and other-net IPs (no domain, no
    # public_ip), the off-network visitor gets tier 4 (other_network).
    client.post("/api/apps", json={
        "title": "TunnelOnly",
        "urls": ["http://10.31.1.9:8989"],  # other-net for 192.168.x visitor
    })
    r = client.get("/api/apps/resolved",
                   environ_overrides={"REMOTE_ADDR": "192.168.1.10"})
    apps = r.get_json()["apps"]
    apps_by_title = {a["title"]: a for a in apps}
    assert apps_by_title["TunnelOnly"]["url"] == "http://10.31.1.9:8989"
    assert apps_by_title["TunnelOnly"]["resolved"]["kind"] == "other_network"


def test_resolved_translation_wins_under_tier1(client, monkeypatch):
    """Translation is a tier-1 side effect, not a separate tier. An
    app URL whose host can be translated onto the visitor's network
    wins with kind=translated — same as a direct same-network IP.
    The domain and public_ip tiers (2 and 3) are not consulted for
    that URL."""
    import ipaddress
    monkeypatch.setattr("services.networks.get_local_networks",
                        lambda: [ipaddress.IPv4Network("10.31.0.0/16"),
                                 ipaddress.IPv4Network("192.168.1.0/24")])
    login(client)
    client.put("/api/settings", json={"ip_translation": {"10.31.1.9": "192.168.1.99"}})
    client.post("/api/apps", json={
        "title": "Trans",
        "urls": [
            "https://should-not-win.example.com",  # domain (tier 2)
            "http://10.31.1.9:8989",  # off-net IP, but translates to 192.168.x
        ],
    })
    r = client.get("/api/apps/resolved",
                   environ_overrides={"REMOTE_ADDR": "192.168.1.10"})
    apps = r.get_json()["apps"]
    # Translation makes the 10.31.1.9 URL reachable as 192.168.1.99
    # (tier 1, kind=translated). The domain is skipped because
    # translation already won.
    assert apps[0]["url"] == "http://192.168.1.99:8989"
    assert apps[0]["resolved"]["kind"] == "translated"


# ---- network awareness: synthesize_urls (the legacy back-compat path) ----
def test_synthesize_urls_prefers_canonical_urls_list():
    """When the app has a ``urls`` field, that's used as-is."""
    from services.networks import synthesize_urls
    assert synthesize_urls({
        "urls": ["https://a.example.com", "https://b.example.com"],
        "domain": "ignored.example.com",
    }) == ["https://a.example.com", "https://b.example.com"]


def test_synthesize_urls_from_structured_shape():
    """The legacy structured shape collapses into one URL per field,
    all sharing scheme/port/path. The data-loss is the documented
    trade-off."""
    from services.networks import synthesize_urls
    urls = synthesize_urls({
        "network_ips": ["10.31.1.9"],
        "domain": "old.example.com",
        "public_ip": "203.0.113.5",
        "scheme": "https",
        "port": 8989,
        "path": "/admin",
    })
    assert urls == [
        "https://10.31.1.9:8989/admin",
        "https://old.example.com:8989/admin",
        "https://203.0.113.5:8989/admin",
    ]


def test_synthesize_urls_falls_back_to_legacy_url():
    """A bare legacy ``url`` field is the last resort."""
    from services.networks import synthesize_urls
    assert synthesize_urls({"url": "https://legacy.example.com"}) == [
        "https://legacy.example.com"
    ]


def test_synthesize_urls_dedupes():
    """The legacy collapse can produce duplicate URLs (e.g. when the
    structured fields overlap); we dedupe, preserving order."""
    from services.networks import synthesize_urls
    assert synthesize_urls({
        "domain": "x.example.com",
        "public_ip": "x.example.com",  # unlikely, but the dedupe should still kick in
    }) == ["http://x.example.com"]


def test_synthesize_urls_empty():
    from services.networks import synthesize_urls
    assert synthesize_urls({}) == []
    assert synthesize_urls({"title": "nothing here"}) == []


# ---- network awareness: settings ----
def test_settings_default_has_empty_translation_and_untranslatable_true(client):
    d = client.get("/api/settings").get_json()
    assert d["ip_translation"] == {}
    assert d["show_untranslatable"] is True
    # The kind-badge debug toggle defaults to off so the home view
    # is clean until the admin opts in.
    assert d["show_resolved_kind"] is False
    # The secondary LAN/domain link defaults to off — one link per card.
    assert d["show_alternate_url"] is False
    # Click behavior defaults to same-tab navigation; the admin can
    # flip it to new-tab on /settings if they want the portal to
    # stay open in the background.
    assert d["open_apps_in_new_tab"] is False


def test_settings_put_open_apps_in_new_tab_requires_auth(client):
    assert client.put("/api/settings", json={"open_apps_in_new_tab": True}).status_code == 401


def test_settings_put_open_apps_in_new_tab(client):
    login(client)
    r = client.put("/api/settings", json={"open_apps_in_new_tab": True})
    assert r.status_code == 200 and r.get_json()["open_apps_in_new_tab"] is True
    assert client.get("/api/settings").get_json()["open_apps_in_new_tab"] is True
    # Round-trip back to False.
    r = client.put("/api/settings", json={"open_apps_in_new_tab": False})
    assert r.status_code == 200 and r.get_json()["open_apps_in_new_tab"] is False


def test_settings_reject_invalid_open_apps_in_new_tab(client):
    login(client)
    for bad in ("yes", 1, 0, None, []):
        r = client.put("/api/settings", json={"open_apps_in_new_tab": bad})
        assert r.status_code == 400, (bad, r.get_json())


def test_settings_put_show_resolved_kind_requires_auth(client):
    assert client.put("/api/settings", json={"show_resolved_kind": True}).status_code == 401


def test_settings_put_show_resolved_kind(client):
    login(client)
    r = client.put("/api/settings", json={"show_resolved_kind": True})
    assert r.status_code == 200 and r.get_json()["show_resolved_kind"] is True
    assert client.get("/api/settings").get_json()["show_resolved_kind"] is True
    # Round-trip back to False.
    r = client.put("/api/settings", json={"show_resolved_kind": False})
    assert r.status_code == 200 and r.get_json()["show_resolved_kind"] is False


def test_settings_reject_invalid_show_resolved_kind(client):
    login(client)
    for bad in ("yes", 1, 0, None, []):
        r = client.put("/api/settings", json={"show_resolved_kind": bad})
        assert r.status_code == 400, (bad, r.get_json())
        assert r.get_json()["error"] == "invalid_show_resolved_kind"


def test_settings_put_ip_translation_requires_auth(client):
    assert client.put("/api/settings", json={"ip_translation": {"1.2.3.4": "5.6.7.8"}}).status_code == 401


def test_settings_put_ip_translation(client):
    login(client)
    r = client.put("/api/settings", json={"ip_translation": {"10.0.0.1": "192.168.1.1"}})
    assert r.status_code == 200
    assert r.get_json()["ip_translation"] == {"10.0.0.1": "192.168.1.1"}


def test_settings_reject_invalid_ip_translation(client):
    login(client)
    # Non-string key
    assert client.put("/api/settings", json={"ip_translation": {1: "2.3.4.5"}}).status_code == 400
    # Non-IPv4 value
    assert client.put("/api/settings", json={"ip_translation": {"1.2.3.4": "bogus"}}).status_code == 400
    # Not a dict
    assert client.put("/api/settings", json={"ip_translation": "nope"}).status_code == 400


def test_settings_put_show_untranslatable(client):
    login(client)
    r = client.put("/api/settings", json={"show_untranslatable": False})
    assert r.status_code == 200 and r.get_json()["show_untranslatable"] is False
    assert client.get("/api/settings").get_json()["show_untranslatable"] is False


def test_settings_put_show_alternate_url(client):
    login(client)
    # Default off: the home view keeps one link per card.
    assert client.get("/api/settings").get_json()["show_alternate_url"] is False
    r = client.put("/api/settings", json={"show_alternate_url": True})
    assert r.status_code == 200 and r.get_json()["show_alternate_url"] is True
    assert client.get("/api/settings").get_json()["show_alternate_url"] is True


def test_settings_reject_invalid_show_alternate_url(client):
    login(client)
    assert client.put("/api/settings", json={"show_alternate_url": "yes"}).status_code == 400
    assert client.put("/api/settings", json={"show_alternate_url": 1}).status_code == 400


def test_settings_reject_invalid_show_untranslatable(client):
    login(client)
    assert client.put("/api/settings", json={"show_untranslatable": "yes"}).status_code == 400
    assert client.put("/api/settings", json={"show_untranslatable": 1}).status_code == 400


# ---- settings: background_color ----
def test_settings_default_background_color_is_empty(client):
    assert client.get("/api/settings").get_json()["background_color"] == ""


def test_settings_put_background_color_requires_auth(client):
    assert client.put("/api/settings", json={"background_color": "#abcdef"}).status_code == 401


def test_settings_put_background_color_hex(client):
    login(client)
    for c in ("#abc", "#aabbcc", "#aabbccdd", "#112233", "#11223344"):
        r = client.put("/api/settings", json={"background_color": c})
        assert r.status_code == 200, (c, r.get_json())
        assert r.get_json()["background_color"] == c


def test_settings_put_background_color_functional(client):
    login(client)
    for c in ("rgb(0,0,0)", "rgba(0, 0, 0, 0.5)", "hsl(0, 0%, 50%)", "hsla(0, 0%, 50%, 0.5)"):
        r = client.put("/api/settings", json={"background_color": c})
        assert r.status_code == 200, (c, r.get_json())
        assert r.get_json()["background_color"] == c


def test_settings_put_background_color_transparent_clears(client):
    login(client)
    client.put("/api/settings", json={"background_color": "#abcdef"})
    r = client.put("/api/settings", json={"background_color": "transparent"})
    assert r.status_code == 200
    assert r.get_json()["background_color"] == "transparent"


def test_settings_put_background_color_empty_string_clears(client):
    login(client)
    client.put("/api/settings", json={"background_color": "#abcdef"})
    r = client.put("/api/settings", json={"background_color": ""})
    assert r.status_code == 200
    assert r.get_json()["background_color"] == ""


def test_settings_reject_bad_background_color(client):
    login(client)
    # CSS-injection-y junk
    for bad in [
        "javascript:alert(1)",
        "expression(alert(1))",
        "red; } body { background: url(",
        "<script>",
        "a" * 201,  # too long
        "rgb(0, 0, 0",  # missing close paren
        "#xyz",
        "1.2.3",  # not a color
    ]:
        r = client.put("/api/settings", json={"background_color": bad})
        assert r.status_code == 400, (bad, r.get_json())
        assert r.get_json()["error"] == "invalid_background_color"


# ---- /api/networks/local ----

def test_local_networks_endpoint_returns_cidrs(client):
    """Public endpoint: returns the host's detected local networks as
    a list of CIDR strings. No auth required (the network list is
    already implicit in the public portal behaviour)."""
    import ipaddress
    import services.networks as net_svc
    # Reset the module cache so the monkeypatched list is what we get.
    net_svc.reset_local_networks_cache()
    r = client.get("/api/networks/local")
    assert r.status_code == 200
    data = r.get_json()
    assert "networks" in data
    # Each entry must parse as a valid IPv4Network.
    for s in data["networks"]:
        ipaddress.IPv4Network(s)  # raises ValueError if bad
    # Restore default for tests that depend on the real detection.
    net_svc.reset_local_networks_cache()


def test_get_local_networks_skips_default_route(monkeypatch):
    """The default-route line in /proc/net/route (destination 0.0.0.0,
    mask 0.0.0.0) is NOT a local network. If we kept it, the
    synthesized 0.0.0.0/0 entry would match every IP, which would
    collapse the "same-network" detection to "always yes" and break
    the resolver's IP-translation tier.

    We feed the parser a fake /proc/net/route that includes the
    default-route line and verify it doesn't show up in the result."""
    import importlib
    import services.networks as net_svc
    net_svc.reset_local_networks_cache()
    # A /proc/net/route line with default route + one real local network.
    fake_lines = [
        ["ens3", "00000000", "01001F0A", "0003", "0", "0", "100", "00000000"],  # default
        ["ens3", "00001F0A", "00000000", "0001", "0", "0", "100", "0000FFFF"],  # 10.31.0.0/16
    ]
    monkeypatch.setattr(net_svc, "_read_proc_route", lambda: fake_lines)
    monkeypatch.setattr(net_svc, "_probe_local_ip", lambda: None)
    nets = net_svc.get_local_networks()
    # Only the real local network should be present.
    assert [str(n) for n in nets] == ["10.31.0.0/16"]
    # The default-route-derived 0.0.0.0/0 must NOT be in the list.
    assert not any(n.prefixlen == 0 for n in nets)
    net_svc.reset_local_networks_cache()


# ---- /api/scan/expand ----

def test_scan_expand_cidr(client, monkeypatch):
    """Expand a /24 with 1 port -> 254 candidates (one per host)."""
    import services.networks as net_svc
    net_svc.reset_local_networks_cache()
    login(client)
    r = client.post("/api/scan/expand", json={
        "cidr": "10.0.0.0/24",
        "ports": [80],
    })
    assert r.status_code == 200, r.get_json()
    data = r.get_json()
    assert data["truncated"] is False
    assert len(data["candidates"]) == 254
    assert data["candidates"][0] == {"ip": "10.0.0.1", "port": 80, "url": "http://10.0.0.1:80/"}
    assert data["candidates"][-1]["ip"] == "10.0.0.254"


def test_scan_expand_cidr_with_ports(client):
    """Expand a /24 with 3 ports -> 762 candidates."""
    login(client)
    r = client.post("/api/scan/expand", json={
        "cidr": "10.0.0.0/24",
        "ports": [80, 443, 8080],
    })
    assert r.status_code == 200
    data = r.get_json()
    assert len(data["candidates"]) == 254 * 3
    # All three ports appear for the first host.
    ips = {c["ip"] for c in data["candidates"]}
    assert ips == {f"10.0.0.{i}" for i in range(1, 255)}


def test_scan_expand_range(client):
    """start/end form: a small explicit range."""
    login(client)
    r = client.post("/api/scan/expand", json={
        "start": "10.0.0.10",
        "end": "10.0.0.12",
        "ports": [80, 443],
    })
    assert r.status_code == 200
    data = r.get_json()
    assert len(data["candidates"]) == 3 * 2
    assert data["candidates"][0]["ip"] == "10.0.0.10"
    assert data["candidates"][-1]["ip"] == "10.0.0.12"


def test_scan_expand_single_host_cidr(client):
    """A /32 (or any prefix that resolves to one host) returns one
    candidate per port. The frontend uses this to support a bare IP
    like ``10.0.0.5`` — the parser internally rewrites it to
    ``10.0.0.5/32``."""
    login(client)
    r = client.post("/api/scan/expand", json={
        "cidr": "10.0.0.5/32",
        "ports": [80, 443, 8080],
    })
    assert r.status_code == 200
    data = r.get_json()
    assert len(data["candidates"]) == 3
    assert all(c["ip"] == "10.0.0.5" for c in data["candidates"])
    ports = sorted(c["port"] for c in data["candidates"])
    assert ports == [80, 443, 8080]


def test_scan_expand_range_reversed_rejected(client):
    """start > end is a 400."""
    login(client)
    r = client.post("/api/scan/expand", json={
        "start": "10.0.0.20",
        "end": "10.0.0.10",
        "ports": [80],
    })
    assert r.status_code == 400
    assert r.get_json()["error"] == "invalid_range"


def test_scan_expand_rejects_loopback(client):
    """127.0.0.0/24 is loopback — a scanning no-no."""
    login(client)
    r = client.post("/api/scan/expand", json={
        "cidr": "127.0.0.0/24",
        "ports": [80],
    })
    assert r.status_code == 400
    assert r.get_json()["error"] == "reserved_range"
    assert r.get_json()["reason"] == "loopback"


def test_scan_expand_rejects_link_local(client):
    """169.254.0.0/16 is link-local — too much noise, also a mistake."""
    login(client)
    r = client.post("/api/scan/expand", json={
        "cidr": "169.254.0.0/16",
        "ports": [80],
    })
    assert r.status_code == 400
    assert r.get_json()["error"] == "reserved_range"


def test_scan_expand_caps_total(client):
    """If a request would produce more than the per-form cap, reject
    with too_many_hosts. The cap for start/end is 1024; for CIDR the
    prefixlen cap (/16) fires first and is checked elsewhere."""
    login(client)
    # 10.0.0.1 .. 10.0.4.0 inclusive = 1024 addresses, which is at the
    # cap (the check is strict greater-than, so 1024 is accepted).
    r = client.post("/api/scan/expand", json={
        "start": "10.0.0.1",
        "end": "10.0.4.0",  # 1024 addresses
        "ports": [80],
    })
    assert r.status_code == 200
    assert len(r.get_json()["candidates"]) == 1024
    # 10.0.0.1 .. 10.0.4.1 = 1025 addresses, just over the cap.
    r = client.post("/api/scan/expand", json={
        "start": "10.0.0.1",
        "end": "10.0.4.1",  # 1025 addresses
        "ports": [80],
    })
    assert r.status_code == 400
    assert r.get_json()["error"] == "too_many_hosts"


def test_scan_expand_rejects_bad_cidr(client):
    """Garbage in -> 400 with a named code."""
    login(client)
    for bad in ("not-a-cidr", "10.0.0.0/40", "", "10.0.0.0.0/24"):
        r = client.post("/api/scan/expand", json={"cidr": bad, "ports": [80]})
        assert r.status_code == 400, (bad, r.get_json())
        assert r.get_json()["error"] == "invalid_cidr", bad


def test_scan_expand_rejects_too_large_cidr(client):
    """Prefix lengths smaller than /16 (i.e. networks larger than /16,
    e.g. /15, /8) are rejected — those would generate tens of
    thousands of candidates."""
    login(client)
    for bad in ("10.0.0.0/15", "10.0.0.0/8"):
        r = client.post("/api/scan/expand", json={"cidr": bad, "ports": [80]})
        assert r.status_code == 400, (bad, r.get_json())
        assert r.get_json()["error"] == "cidr_too_large", bad


def test_scan_expand_rejects_too_many_ports(client):
    """More than 1024 ports -> 400 too_many_ports."""
    login(client)
    r = client.post("/api/scan/expand", json={
        "cidr": "10.0.0.0/30",  # 4 hosts so total < 4096; only the port cap trips
        "ports": list(range(1, 1100)),  # 1099 entries
    })
    assert r.status_code == 400
    assert r.get_json()["error"] == "too_many_ports"


def test_scan_expand_accepts_4_hosts_x_1024_ports(client):
    """The realistic upper bound: 4 IPs × 1024 ports = 4096 candidates
    (the total cap). This is exactly the shape we expect a user to
    scan — a few specific hosts against the top-1024 ports. We use
    the start/end form so the host count is exactly what we say it
    is (a /30 has 2 usable hosts, not 4)."""
    login(client)
    r = client.post("/api/scan/expand", json={
        "start": "10.0.0.1",
        "end": "10.0.0.4",  # 4 addresses
        "ports": list(range(1, 1025)),  # 1024 ports
    })
    assert r.status_code == 200
    data = r.get_json()
    assert data["truncated"] is False
    assert len(data["candidates"]) == 4 * 1024
    # Each (host, port) pair appears exactly once.
    pairs = {(c["ip"], c["port"]) for c in data["candidates"]}
    assert len(pairs) == 4 * 1024


def test_scan_expand_rejects_missing_ports(client):
    """No ports -> 400 ports_required."""
    login(client)
    r = client.post("/api/scan/expand", json={"cidr": "10.0.0.0/24"})
    assert r.status_code == 400
    assert r.get_json()["error"] == "ports_required"


def test_scan_expand_rejects_missing_target(client):
    """No cidr and no start/end -> 400 target_required."""
    login(client)
    r = client.post("/api/scan/expand", json={"ports": [80]})
    assert r.status_code == 400
    assert r.get_json()["error"] == "target_required"


def test_scan_expand_requires_login(client):
    """Unauthenticated -> 401."""
    r = client.post("/api/scan/expand", json={"cidr": "10.0.0.0/24", "ports": [80]})
    assert r.status_code == 401


def test_scan_expand_dedupes_ports(client):
    """Duplicate ports in the input are collapsed, so the candidate
    count reflects unique ports only."""
    login(client)
    r = client.post("/api/scan/expand", json={
        "cidr": "10.0.0.0/30",  # 2 hosts
        "ports": [80, 80, 443, 443, 443],
    })
    assert r.status_code == 200
    assert len(r.get_json()["candidates"]) == 2 * 2


def test_scan_expand_validates_port_range(client):
    """Ports must be 1..65535. 0 and 70000 are out of range."""
    login(client)
    for bad_port in (0, -1, 65536, 70000):
        r = client.post("/api/scan/expand", json={
            "cidr": "10.0.0.0/24", "ports": [bad_port],
        })
        assert r.status_code == 400, (bad_port, r.get_json())
        assert r.get_json()["error"] == "invalid_port"


# ---- icons resolve in the browser; the server is not asked --------------

def test_favicon_endpoint_is_removed(client):
    """Icons resolve entirely in the browser, so the old server-side lookup
    is gone. Any shape of call must 404, not fall back to scraping."""
    for path in ("/api/favicon", "/api/favicon?app=x", "/api/favicon?url=http://example.com"):
        r = client.get(path)
        assert r.status_code == 404, (path, r.status_code)


def test_service_worker_precache_name_is_bumped(client):
    """An installed PWA must drop the old api.js on activation, or it runs
    the removed resolver for one load."""
    r = client.get("/sw.js")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "nasportal-shell-v2" in body
    assert "nasportal-shell-v1" not in body


def test_apps_payload_lists_every_url_to_probe(client):
    """The browser cannot know which of an app's URLs it can reach, so the
    payload carries all of them: the resolved pick first, then the stored
    urls, then the legacy single url that the resolver ignores once
    structured urls exist."""
    login(client)
    r = client.post("/api/apps", json={
        "title": "Truenas",
        "urls": ["http://172.23.1.9/ui/dashboard"],
    })
    assert r.status_code == 201, r.get_json()
    aid = r.get_json()["id"]
    # The legacy field is only settable through an update with no urls, so
    # write it straight into the store to reproduce the real data.
    from storage import file_lock, load_json, save_json
    with file_lock("apps.json"):
        store = load_json("apps.json")
        for a in store["apps"]:
            if a["id"] == aid:
                a["url"] = "http://10.31.1.9/ui/dashboard"
        save_json("apps.json", store)

    body = client.get("/api/apps").get_json()
    app = next(a for a in body["apps"] if a["id"] == aid)
    assert app["probe_urls"][0] == app["url"], app["probe_urls"]
    assert "http://172.23.1.9/ui/dashboard" in app["probe_urls"]
    assert "http://10.31.1.9/ui/dashboard" in app["probe_urls"], app["probe_urls"]
