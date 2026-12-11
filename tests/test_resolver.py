"""The resolver answers only when exactly one reviewed entry fits, and says why otherwise."""

from __future__ import annotations

import pytest

from apb_catalog.resolver import (
    AbsentLevel,
    FieldRequest,
    PendingEntry,
    Resolution,
    ReviewedLevel,
    UnreviewedLevel,
)
from apb_catalog.source import (
    Evidence,
    Reference,
    ReviewedRule,
    RuleVariant,
    SourceEntry,
    VendorEntries,
)

VARIANT = RuleVariant(level="peptidoform_ion", software_version_pattern="^1\\.")


def _entry(name: str, location: str = "layers", key: str = "pep") -> SourceEntry:
    return SourceEntry.model_validate(
        {
            "entry_id": f"vendor.peptidoform_ion.{name}",
            "software_version_pattern": ("^1\\.",),
            "reference": {"level": "peptidoform_ion", "location": location, "name": name},
            "key": key,
            "evidence": Evidence(basis="test"),
        }
    )


def _level(*entries: SourceEntry) -> ReviewedLevel:
    vendor = VendorEntries(
        software_name="Vendor",
        variants=(VARIANT,),
        entries=entries,
    )
    return ReviewedLevel("peptidoform_ion", ReviewedRule(vendor, VARIANT), entries)


def _request(location: str | None = "layers", key: str | None = None) -> FieldRequest:
    return FieldRequest.model_validate(
        {"level": "peptidoform_ion", "location": location, "key": key}
    )


def test_one_matching_entry_resolves_to_its_reference() -> None:
    """A single entry of the key asked for is the answer."""
    resolution = _level(_entry("PEP"), _entry("Q_Value", key="q_value")).resolve(
        _request(key="pep")
    )
    assert resolution.status == "resolved"
    assert resolution.reference == Reference(level="peptidoform_ion", location="layers", name="PEP")


def test_pep_and_q_value_are_never_interchangeable() -> None:
    """Asking for a PEP never returns a q-value, even when it is the only confidence field."""
    resolution = _level(_entry("Q_Value", key="q_value")).resolve(_request(key="pep"))
    assert resolution.status == "missing"
    assert resolution.reference is None


def test_two_matching_entries_are_ambiguous_and_both_are_reported() -> None:
    """The resolver never picks the first match."""
    level = _level(_entry("EG_Qvalue", key="q_value"), _entry("FG_Qvalue", key="q_value"))
    answer = level.resolve(_request(key="q_value"))
    assert answer.status == "ambiguous"
    assert [candidate.reference.name for candidate in answer.candidates] == [
        "EG_Qvalue",
        "FG_Qvalue",
    ]


def test_location_restricts_candidates() -> None:
    """A layer request ignores var columns with the same meaning."""
    level = _level(_entry("PEP", location="var"))
    assert level.resolve(_request(location="layers")).status == "missing"
    assert level.resolve(_request(location="var")).status == "resolved"


def test_an_unreviewed_level_answers_unknown_with_its_reason() -> None:
    """Without a reviewed rule no meaning can be asserted, not even absence."""
    answer = UnreviewedLevel("peptidoform_ion", "Vendor", "^1\\.", "never reviewed").resolve(
        _request()
    )
    assert (answer.status, answer.reasons) == ("unknown", ("never reviewed",))
    assert UnreviewedLevel("peptidoform_ion", None, None, "none").entries == ()


def test_an_absent_level_answers_missing() -> None:
    """Asking about a level the result lacks is a missing answer."""
    assert AbsentLevel("peptide").resolve(_request()).status == "missing"


def test_a_resolution_carries_a_reference_exactly_when_resolved() -> None:
    """The stored record cannot claim an answer without a reference, or the reverse."""
    with pytest.raises(ValueError, match="exactly when it is resolved"):
        Resolution(request=_request(), status="resolved")
    with pytest.raises(ValueError, match="exactly when it is resolved"):
        Resolution(
            request=_request(),
            status="missing",
            reference=Reference(level="peptidoform_ion", location="layers", name="PEP"),
        )


def test_a_pending_entry_makes_its_answer_unknown_with_the_reason() -> None:
    """A field a producer has not written yet is not absent; the answer says what to run."""
    pending = PendingEntry(_entry("Tool_Q", "var", key="q_value"), "tool has not run; run `tool`")
    vendor = VendorEntries(
        software_name="Vendor",
        variants=(VARIANT,),
        entries=(_entry("PEP"),),
    )
    level = ReviewedLevel(
        "peptidoform_ion", ReviewedRule(vendor, VARIANT), (_entry("PEP"),), (pending,)
    )
    answer = level.resolve(_request(location="var", key="q_value"))
    assert (answer.status, answer.reasons) == ("unknown", ("tool has not run; run `tool`",))
    assert answer.offered() == ("q_value",)
    assert level.resolve(_request(key="pep")).status == "resolved"


def test_a_var_request_reads_varm_tables_too() -> None:
    """var and varm both hold one value per feature, so a var request reads either."""
    flag = SourceEntry.model_validate(
        {
            "entry_id": "vendor.peptidoform_ion.flag",
            "software_version_pattern": ("^1\\.",),
            "reference": {
                "level": "peptidoform_ion",
                "location": "varm",
                "name": "flag",
                "table": "checks",
            },
            "key": "pep",
            "evidence": Evidence(basis="test"),
        }
    )
    level = _level(flag)
    assert level.resolve(_request(location="var")).status == "resolved"
    assert level.resolve(_request(location="layers")).status == "missing"
