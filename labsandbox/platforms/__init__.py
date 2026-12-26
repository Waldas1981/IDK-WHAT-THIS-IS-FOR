"""Platform adapters and detection."""

from __future__ import annotations

from pathlib import Path

from labsandbox.platforms.adapters import (
    CAdapter, MinecraftJavaModAdapter, NodeAdapter, PythonApplicationAdapter,
    ApiServiceAdapter, SqliteDatabaseAdapter,
)
from labsandbox.platforms.adapters import PLANNED_PLATFORMS
from labsandbox.platforms.base import PlatformAdapter

__all__ = ["ADAPTERS", "PLANNED_PLATFORMS", "PlatformAdapter", "by_name", "detect"]

# Order matters: more specific markers first (an API project may also contain pyproject.toml).
ADAPTERS: tuple[PlatformAdapter, ...] = (
    ApiServiceAdapter(), SqliteDatabaseAdapter(), PythonApplicationAdapter(), NodeAdapter(), CAdapter(),
    MinecraftJavaModAdapter(),
)


def detect(project: Path) -> PlatformAdapter | None:
    """Return the first adapter whose marker files are present, or None (unsupported)."""
    for adapter in ADAPTERS:
        if adapter.detect(project):
            return adapter
    return None


def by_name(name: str) -> PlatformAdapter:
    for adapter in ADAPTERS:
        if adapter.name == name:
            return adapter
    raise KeyError(f"no adapter named {name!r}; known: {', '.join(a.name for a in ADAPTERS)}")
