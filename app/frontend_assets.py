"""Public install metadata and offline assets; never reads financial storage."""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter(include_in_schema=False)
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"
ICON_NAMES = frozenset(
    {"icon.svg", "icon-192.png", "icon-512.png", "maskable-512.png", "apple-touch-icon.png"}
)


def public_file(relative: str, media_type: str) -> FileResponse:
    path = FRONTEND_DIR / relative
    if not path.is_file():
        raise HTTPException(503, "Frontend is not built. Run npm run build in frontend/.")
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "no-cache"})


@router.get("/manifest.webmanifest")
def manifest() -> FileResponse:
    return public_file("manifest.webmanifest", "application/manifest+json")


@router.get("/sw.js")
def service_worker() -> FileResponse:
    return public_file("sw.js", "text/javascript")


@router.get("/offline.html")
def offline_page() -> FileResponse:
    return public_file("offline.html", "text/html")


@router.get("/icons/{name}")
def icon(name: str) -> FileResponse:
    if name not in ICON_NAMES:
        raise HTTPException(404, "Icon not found.")
    return public_file(f"icons/{name}", "image/svg+xml" if name.endswith(".svg") else "image/png")
