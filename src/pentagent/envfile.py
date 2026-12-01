"""Minimal .env loader (no extra dependency). Existing environment variables win."""
from __future__ import annotations

import os
from pathlib import Path

from pentagent.protocol import HOME


def load_env(path: Path | None = None) -> None:
    p = path or HOME / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if v and k not in os.environ:
            os.environ[k] = v
