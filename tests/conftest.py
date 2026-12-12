"""A synthetic plugin set, installed as if a package registered it."""

from __future__ import annotations

from pathlib import Path

import pytest

TESTS = Path(__file__).parent


@pytest.fixture
def toy_set(monkeypatch: pytest.MonkeyPatch) -> str:
    """Register ``tests/toy_set`` as the plugin set ``toy``; its loaded set stays cached."""
    monkeypatch.setattr("apb_catalog.source._plugin_folders", lambda: {"toy": TESTS / "toy_set"})
    return "toy"


@pytest.fixture
def keyless_set(monkeypatch: pytest.MonkeyPatch) -> str:
    """Register ``tests/keyless_set`` as the plugin set ``keyless``: a set with no keys yet, so
    no requirements."""
    monkeypatch.setattr(
        "apb_catalog.source._plugin_folders", lambda: {"keyless": TESTS / "keyless_set"}
    )
    return "keyless"
