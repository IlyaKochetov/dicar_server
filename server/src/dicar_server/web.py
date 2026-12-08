from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

WEB_ROOT = Path(__file__).with_name("web")
WEB_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' https://tile.openstreetmap.org; connect-src 'self'; worker-src 'self'; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}


def mount_web(app: FastAPI) -> None:
    @app.get("/", include_in_schema=False)
    async def index():
        return FileResponse(WEB_ROOT / "index.html", headers=WEB_HEADERS)

    @app.get("/manifest.webmanifest", include_in_schema=False)
    async def manifest():
        return FileResponse(
            WEB_ROOT / "manifest.webmanifest", media_type="application/manifest+json"
        )

    @app.get("/sw.js", include_in_schema=False)
    async def service_worker():
        return FileResponse(
            WEB_ROOT / "sw.js",
            media_type="text/javascript",
            headers={"Service-Worker-Allowed": "/"},
        )

    assets = StaticFiles(directory=WEB_ROOT)
    app.mount("/app-assets/v14", assets, name="app-assets-v14")
    app.mount("/app-assets/v13", assets, name="app-assets-v13")
    app.mount("/app-assets/v12", assets, name="app-assets-v12")
    app.mount("/app-assets/v11", assets, name="app-assets-v11")
    app.mount("/app-assets/v10", assets, name="app-assets-v10")
    app.mount("/app-assets/v9", assets, name="app-assets-v9")
    app.mount("/app-assets/v8", assets, name="app-assets-v8")
    app.mount("/app-assets/v7", assets, name="app-assets-v7")
    # Older workers cache the previous asset paths while this shell rolls out.
    app.mount("/app-assets/v6", assets, name="app-assets-v6")
    app.mount("/app-assets", assets, name="app-assets")
