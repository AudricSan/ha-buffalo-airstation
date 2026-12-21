"""Test setup: load the integration modules without Home Assistant.

``custom_components/buffalo_airstation/__init__.py`` imports Home Assistant,
which is not needed to test the parsers and the API client. The package is
registered as a bare namespace so only the pure modules get imported.
"""

from __future__ import annotations

from pathlib import Path
import sys
import types

import pytest

ROOT = Path(__file__).resolve().parent.parent
PACKAGE_DIR = ROOT / "custom_components" / "buffalo_airstation"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _stub_package(name: str, path: Path) -> None:
    if name in sys.modules:
        return
    module = types.ModuleType(name)
    module.__path__ = [str(path)]  # type: ignore[attr-defined]
    sys.modules[name] = module


_stub_package("custom_components", ROOT / "custom_components")
_stub_package("custom_components.buffalo_airstation", PACKAGE_DIR)


@pytest.fixture
def fixture_text():
    """Read a fixture file as text (UTF-8, line endings untouched)."""

    def _read(name: str) -> str:
        return (FIXTURES / name).read_bytes().decode("utf-8")

    return _read
