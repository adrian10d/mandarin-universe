"""Pytest configuration hook normalizing slash-separated --cov=src/<mod> arguments for coverage.py."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def pytest_configure(config: Any) -> None:
    """Normalizes --cov=src/<module> path arguments into dotted module names before collection."""
    cov_plugin = config.pluginmanager.getplugin("_cov")
    if cov_plugin is None or getattr(cov_plugin, "cov_controller", None) is None:
        return
    cov_source = getattr(cov_plugin.options, "cov_source", None)
    if not isinstance(cov_source, list):
        return
    normalized: list[str] = []
    changed = False
    for item in cov_source:
        if isinstance(item, str) and "/" in item and not Path(item).is_dir():
            normalized.append(item.removesuffix(".py").replace("/", "."))
            changed = True
        elif isinstance(item, str):
            normalized.append(item)
    if changed:
        old_cov = getattr(cov_plugin.cov_controller, "cov", None)
        if old_cov is not None:
            old_cov.stop()
            old_cov.erase()
        cov_plugin.options.cov_source = normalized
        cov_plugin.start(type(cov_plugin.cov_controller))
