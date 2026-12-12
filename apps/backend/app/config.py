"""Runtime settings loaded from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    series_id: str
    lookback_days: int
    cache_ttl_seconds: int
    http_timeout_seconds: float
    valet_base_url: str

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            series_id=os.getenv("BOC_SERIES_ID", "V39079"),
            lookback_days=int(os.getenv("BOC_LOOKBACK_DAYS", "1825")),
            cache_ttl_seconds=int(os.getenv("CACHE_TTL_SECONDS", "21600")),
            http_timeout_seconds=float(os.getenv("HTTP_TIMEOUT_SECONDS", "15")),
            valet_base_url=os.getenv(
                "BOC_VALET_BASE_URL", "https://www.bankofcanada.ca/valet"
            ).rstrip("/"),
        )

    @property
    def source_url(self) -> str:
        return f"{self.valet_base_url}/observations/{self.series_id}/json"
