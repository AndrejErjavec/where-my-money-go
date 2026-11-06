"""Smoke-test an image with an isolated volume and no published ports or AI calls.

Run: python3 deploy/container_smoke.py transaction-categorizer:local
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from uuid import uuid4


def inside(phase: str) -> None:
    assert os.getuid() == 10001, "Runtime must be non-root"
    base = "http://127.0.0.1:8000"
    for attempt in range(60):
        try:
            with urllib.request.urlopen(base + "/health", timeout=2) as response:
                assert json.load(response) == {"status": "ok"}
            break
        except (urllib.error.URLError, TimeoutError):
            if attempt == 59:
                raise
            time.sleep(1)

    def get(path: str) -> bytes:
        with urllib.request.urlopen(base + path, timeout=10) as response:
            assert response.status == 200
            return response.read()

    html = get("/").decode()
    assets = re.findall(r'(?:src|href)="(/assets/[^\"]+)"', html)
    assert assets, "Production HTML must reference built assets"
    for asset in assets:
        assert get(asset)
    for path in ("/manifest.webmanifest", "/sw.js", "/offline.html", "/icons/icon-192.png"):
        assert get(path)
    get("/api/ledger/context")
    page = json.loads(get("/api/ledger/transactions"))
    assert page["total"] == (0 if phase == "first" else 1)

    # Synthetic data only; explicitly bypass classification. Network access is
    # also disabled for the container, so this cannot reach a live AI provider.
    csv = "RAČUN;DATUM VALUTE;DOBRO;BREME;NAMEN\nTEST-DOCKER;2026-01-01;;12,34;Synthetic container shop\n"
    boundary = "container-smoke-boundary"
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="classify"\r\n\r\nfalse\r\n'
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="synthetic.csv"\r\n'
        f"Content-Type: text/csv\r\n\r\n{csv}\r\n--{boundary}--\r\n"
    ).encode()
    request = urllib.request.Request(
        base + "/api/ledger/imports",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        assert response.status == (201 if phase == "first" else 200)
        outcome = json.load(response)
        classification = outcome["classification"]
        assert classification is None or classification["api_calls"] == 0
    page = json.loads(get("/api/ledger/transactions"))
    assert page["total"] == 1
    assert page["entries"][0]["amount"] == "12.34"
    assert page["entries"][0]["direction"] == "expense"


def main(image: str) -> None:
    name = "categorizer-smoke-" + uuid4().hex
    volume = name + "-data"

    def docker(*args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["docker", *args], check=True, text=True, **kwargs)

    source = Path(__file__).read_text()
    docker("volume", "create", volume)
    try:
        for phase in ("first", "restored"):
            docker(
                "run",
                "--detach",
                "--name",
                name,
                "--network",
                "none",
                "--read-only",
                "--tmpfs",
                "/tmp:rw,noexec,nosuid,size=64m",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges:true",
                "--mount",
                f"type=volume,src={volume},dst=/app/data",
                image,
            )
            try:
                docker("exec", "-i", name, "python", "-", "--inside", phase, input=source)
            except BaseException:
                subprocess.run(["docker", "logs", name], check=False)
                raise
            finally:
                docker("rm", "--force", name)
    finally:
        docker("volume", "rm", volume)
    print("Container smoke test passed: assets, import, and persistence after recreation.")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--inside":
        inside(sys.argv[2])
    elif len(sys.argv) == 2:
        main(sys.argv[1])
    else:
        raise SystemExit("Usage: python3 deploy/container_smoke.py IMAGE")
