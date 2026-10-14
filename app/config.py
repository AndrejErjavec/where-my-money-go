from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_environment(path: str | Path | None = None) -> bool:
    env_path = Path(path) if path is not None else PROJECT_ROOT / ".env"
    return load_dotenv(dotenv_path=env_path, override=False)
