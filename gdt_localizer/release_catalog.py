"""Trusted per-platform dictionaries shipped with the desktop application."""
from __future__ import annotations

import json
import platform
from pathlib import Path
from typing import Any


def host_platform() -> str:
    return {"Windows": "windows", "Darwin": "macos", "Linux": "linux"}.get(
        platform.system(), platform.system().lower()
    )


def host_arch() -> str:
    machine = platform.machine().lower()
    return {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64"}.get(machine, machine)


def release_targets(
    platform: str | None = None, arch: str | None = None
) -> list[dict[str, Any]]:
    """Return the catalog for this process architecture, including Rosetta builds."""
    data = json.loads(Path(__file__).with_name("release_catalog.json").read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or not isinstance(data.get("targets"), list):
        raise ValueError("Unsupported desktop release catalog")
    target_platform = platform or host_platform()
    target_arch = arch or host_arch()
    return [dict(target) for target in data["targets"]
            if target.get("platform") == target_platform and target.get("arch") == target_arch]


def all_release_targets() -> list[dict[str, Any]]:
    data = json.loads(Path(__file__).with_name("release_catalog.json").read_text(encoding="utf-8"))
    return [dict(target) for target in data["targets"]]
