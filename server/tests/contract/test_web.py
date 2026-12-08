import re
from xml.etree import ElementTree


def test_mobile_app_shell_and_assets(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "DiCar" in response.text
    assert 'name="viewport"' in response.text
    assert 'rel="manifest"' in response.text
    assert "script-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assets = re.findall(r'(?:src|href)="(/app-assets/[^"#]+)', response.text)
    assert assets
    for asset in assets:
        assert client.get(asset).status_code == 200, asset
    assert 'href="/app-assets/v14/vendor/bootstrap.min.css"' in response.text
    bootstrap = client.get("/app-assets/v14/vendor/bootstrap.min.css")
    assert "Bootstrap  v5.3.9" in bootstrap.text or "Bootstrap v5.3.9" in bootstrap.text
    sprite = client.get("/app-assets/v14/vendor/tabler-icons.svg")
    assert sprite.status_code == 200
    symbols = ElementTree.fromstring(sprite.content).findall("{http://www.w3.org/2000/svg}symbol")
    icon_ids = {symbol.attrib["id"] for symbol in symbols}
    references = set(re.findall(r'tabler-icons\.svg#([^"\s]+)', response.text))
    assert "settings" in references <= icon_ids
    for asset in ("dashboard.js", "qr.js", "vendor/jsqr.js", "vendor/jsqr-LICENSE.txt"):
        assert client.get("/app-assets/" + asset).status_code == 200


def test_remote_navigation_and_appearance_settings(client):
    response = client.get("/")
    assert re.findall(r'data-tab="([a-z]+)"', response.text) == ["overview", "cards", "server"]
    assert '<dialog id="settings-dialog"' in response.text
    assert 'id="overlay-button"' not in response.text
    selectors = re.findall(r'<select[^>]+data-theme-select[^>]*>(.*?)</select>', response.text, re.S)
    assert len(selectors) == 2
    assert all(re.findall(r'<option value="([a-z]+)"', select) == ["system", "light", "dark"]
               for select in selectors)
    languages = re.findall(
        r'<select[^>]+data-language-select[^>]*>(.*?)</select>', response.text, re.S
    )
    assert len(languages) == 2
    assert all(re.findall(r'<option value="([a-z]+)"', select) == ["system", "en", "ru"]
               for select in languages)


def test_location_map_uses_tiles_with_local_markers(client):
    response = client.get("/")
    assert "img-src 'self' https://tile.openstreetmap.org;" in response.headers[
        "content-security-policy"
    ]
    assert re.search(r'<div id="location-map"[^>]*\shidden(?:\s[^>]*)?>', response.text)
    assert response.text.index('id="location-map"') < response.text.index('id="location-coordinates"')
    assert 'id="location-copy"' in response.text
    leaflet = client.get("/app-assets/v14/vendor/leaflet.js")
    assert "/app-assets/vendor/leaflet-empty.gif" in leaflet.text
    assert client.get("/app-assets/vendor/leaflet-empty.gif").headers["content-type"] == "image/gif"


def test_pwa_manifest_icons_and_root_worker(client):
    response = client.get("/manifest.webmanifest")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/manifest+json")
    manifest = response.json()
    assert manifest["start_url"] == "/"
    assert manifest["scope"] == "/"
    assert manifest["display"] == "standalone"
    for icon in manifest["icons"]:
        response = client.get(icon["src"])
        assert response.status_code == 200
        assert response.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert {icon["sizes"] for icon in manifest["icons"]} >= {"192x192", "512x512"}
    worker = client.get("/sw.js")
    assert worker.status_code == 200
    assert "javascript" in worker.headers["content-type"]
    assert worker.headers["cache-control"] == "no-store"
    assert worker.headers["service-worker-allowed"] == "/"
    for asset in (
        "dashboard.js", "theme.js", "vehicle-profile.js", "gps-history.js", "gps-route.js",
        "i18n.js", "ru.js",
        "vendor/bootstrap.min.css", "vendor/tabler-icons.svg", "location-map.js",
        "vendor/leaflet.css", "vendor/leaflet.js",
    ):
        path = "/app-assets/v14/" + asset
        assert f'"{path}"' in worker.text
        assert client.get(path).status_code == 200


def test_web_does_not_shadow_api_or_expose_source(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/v1/vehicles").status_code == 401
    assert client.get("/app-assets/config.py").status_code == 404
    assert client.get("/app-assets/%2e%2e/config.py").status_code == 404
    assert client.get("/unknown").status_code == 404
