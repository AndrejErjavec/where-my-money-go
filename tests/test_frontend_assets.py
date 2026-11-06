import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.frontend_assets import ICON_NAMES
from app.main import app


class FrontendAssetTests(unittest.TestCase):
    def test_public_assets_have_correct_types_and_revalidate(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "icons").mkdir()
            files = {
                "manifest.webmanifest": "application/manifest+json",
                "sw.js": "text/javascript",
                "offline.html": "text/html",
            }
            for name in ICON_NAMES:
                files[f"icons/{name}"] = "image/svg+xml" if name.endswith(".svg") else "image/png"
            for name in files:
                (root / name).write_bytes(b"synthetic public asset")
            with patch("app.frontend_assets.FRONTEND_DIR", root), TestClient(app) as client:
                for name, media_type in files.items():
                    with self.subTest(name=name):
                        response = client.get(f"/{name}")
                        self.assertEqual(response.status_code, 200)
                        self.assertTrue(response.headers["content-type"].startswith(media_type))
                        self.assertEqual(response.headers["cache-control"], "no-cache")
                        self.assertEqual(response.content, b"synthetic public asset")
                self.assertEqual(client.get("/icons/unknown.png").status_code, 404)
                self.assertEqual(client.get("/icons/%2e%2e%2Fprivate.txt").status_code, 404)

    def test_unbuilt_assets_return_setup_error_without_storage_initialization(self):
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch("app.frontend_assets.FRONTEND_DIR", Path(directory)),
                TestClient(app) as client,
            ):
                for path in (
                    "/sw.js",
                    "/manifest.webmanifest",
                    "/offline.html",
                    "/icons/icon-192.png",
                ):
                    response = client.get(path)
                    self.assertEqual(response.status_code, 503)
                    self.assertIn("npm run build", response.json()["detail"])
