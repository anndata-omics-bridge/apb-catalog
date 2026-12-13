"""The published JSON Schema must describe the snapshot model this package writes."""

from __future__ import annotations

import json

from apb_catalog.snapshot import packaged_json_schema, snapshot_json_schema
from apb_catalog.source import SourceEntry, packaged_set


def test_the_packaged_schema_matches_the_snapshot_model() -> None:
    """Regenerate with ``make schema`` after changing the snapshot contract."""
    assert json.loads(packaged_json_schema()) == snapshot_json_schema()


def test_key_citations_are_not_copied_into_snapshot_entries() -> None:
    sources = packaged_set("proteobench")
    keys = {key.key: key for key in sources.keys}
    assert keys["q_value"].evidence_url
    entries = [e for vendor in sources.vendors for e in vendor.entries if e.key == "q_value"]
    assert all(e.evidence.source is None for e in entries)
    assert any(e.evidence.basis == keys["q_value"].definition for e in entries)
    assert any(e.evidence.basis != keys["q_value"].definition for e in entries)

    # A saved 0.11 entry can still carry its original source.
    saved = entries[0].model_dump(mode="json")
    saved["evidence"]["source"] = "https://example.org/previous"
    assert SourceEntry.model_validate(saved).model_dump(mode="json") == saved
