"""Environment configuration for the advisory API."""

import os
import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    ingestion_api_key: str | None = field(default=None, repr=False)
    ingestion_max_body_bytes: int = 65_536

    @classmethod
    def from_env(cls) -> "Settings":
        api_key = os.environ.get("QUANTFLOW_INGESTION_API_KEY") or None
        if api_key is not None and not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", api_key):
            raise ValueError("QUANTFLOW_INGESTION_API_KEY must be 32–256 URL-safe characters")

        body_limit = os.environ.get("QUANTFLOW_INGESTION_MAX_BODY_BYTES") or "65536"
        if not re.fullmatch(r"[0-9]{1,7}", body_limit) or not 1 <= int(body_limit) <= 1_048_576:
            raise ValueError("QUANTFLOW_INGESTION_MAX_BODY_BYTES must be between 1 and 1048576")

        return cls(ingestion_api_key=api_key, ingestion_max_body_bytes=int(body_limit))
