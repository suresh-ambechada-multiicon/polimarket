"""Runtime configuration. Loaded from .env, overridable by environment."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    db_path: Path
    data_root: Path
    open_data_api_key: str | None
    user_agent: str
    request_timeout: float
    request_delay: float

    @property
    def blob_root(self) -> Path:
        """Where fetched bytes live, addressed by sha256."""
        return self.data_root / "blobs"


def load_settings() -> Settings:
    data_root = Path(os.getenv("POLIMARKET_DATA_ROOT", PROJECT_ROOT / "data"))
    return Settings(
        db_path=Path(os.getenv("POLIMARKET_DB", data_root / "polimarket.db")),
        data_root=data_root,
        open_data_api_key=os.getenv("OPEN_DATA_API_KEY"),
        user_agent=os.getenv(
            "POLIMARKET_USER_AGENT",
            "polimarket-research/0.1 (+contact: set POLIMARKET_USER_AGENT)",
        ),
        request_timeout=float(os.getenv("POLIMARKET_TIMEOUT", "30")),
        request_delay=float(os.getenv("POLIMARKET_DELAY", "1.0")),
    )


settings = load_settings()
