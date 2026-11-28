"""Runtime configuration from environment variables, read once at startup.

Invalid values fail fast at startup, so a deploy with a typo never comes up half-configured.

* ``CHARTLINT_CORS_ORIGINS``: comma-separated origins allowed to call the API from a
  browser, e.g. ``https://chartlint.vercel.app``. Default: the local dev server.
* ``CHARTLINT_MAX_BODY_BYTES``: largest accepted request body. Default: 5 MB, which fits
  a Vega-Lite spec with tens of thousands of inline rows.
* ``CHARTLINT_DOCS``: ``false`` hides ``/docs``, ``/redoc`` and ``/openapi.json``.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

DEV_ORIGIN = "http://localhost:5173"
DEFAULT_MAX_BODY_BYTES = 5_000_000


@dataclass(frozen=True, slots=True)
class ApiConfig:
    cors_origins: tuple[str, ...] = (DEV_ORIGIN,)
    max_body_bytes: int = DEFAULT_MAX_BODY_BYTES
    docs: bool = True

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> ApiConfig:
        env = os.environ if env is None else env
        origins = tuple(
            origin.strip().rstrip("/")
            for origin in env.get("CHARTLINT_CORS_ORIGINS", DEV_ORIGIN).split(",")
            if origin.strip()
        )
        for origin in origins:
            if origin == "*" or not origin.startswith(("http://", "https://")):
                raise ValueError(
                    f"CHARTLINT_CORS_ORIGINS entries must be full origins like "
                    f"https://example.com, not {origin!r}"
                )
        raw_limit = env.get("CHARTLINT_MAX_BODY_BYTES", str(DEFAULT_MAX_BODY_BYTES))
        if not raw_limit.isdigit() or int(raw_limit) < 1024:
            raise ValueError("CHARTLINT_MAX_BODY_BYTES must be a whole number of at least 1024")
        docs = env.get("CHARTLINT_DOCS", "true").strip().lower()
        if docs not in ("true", "false"):
            raise ValueError("CHARTLINT_DOCS must be true or false")
        return cls(cors_origins=origins, max_body_bytes=int(raw_limit), docs=docs == "true")
