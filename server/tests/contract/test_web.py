import re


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
    assert 'icons.svg#logo"' not in response.text
    assert '/app-assets/car.png' in response.text
    for asset in ("dashboard.js", "qr.js", "vendor/jsqr.js", "vendor/jsqr-LICENSE.txt"):
        assert client.get("/app-assets/" + asset).status_code == 200


def test_head_unit_navigation_and_settings(client):
    response = client.get("/")
    assert re.findall(r'data-tab="([a-z]+)"', response.text) == [
        "twin", "cards", "hardware", "server",
    ]
    assert '<dialog id="settings-dialog"' in response.text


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
    assert '"/app-assets/v4/dashboard.js"' in worker.text
    assert client.get("/app-assets/v4/dashboard.js").status_code == 200


def test_web_does_not_shadow_api_or_expose_source(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/v1/vehicles").status_code == 401
    assert client.get("/app-assets/config.py").status_code == 404
    assert client.get("/app-assets/%2e%2e/config.py").status_code == 404
    assert client.get("/unknown").status_code == 404
