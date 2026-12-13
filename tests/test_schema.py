"""``schema.sql`` checks the catalog tables: the packaged and plugin data load clean, and each
deliberate break is caught by the rule, view or foreign key named for it."""

from __future__ import annotations

import csv
import logging
import shutil
from collections.abc import Callable
from importlib import resources
from pathlib import Path

import pytest

from apb_catalog.source import catalog_version, load_tables
from tests.conftest import TESTS

DATA = Path(str(resources.files("apb_catalog").joinpath("data")))

type Rows = list[dict[str, str]]
type Break = Callable[[Rows], None]


def test_the_packaged_and_toy_plugin_data_load_clean(caplog: pytest.LogCaptureFixture) -> None:
    """No row is refused, no foreign key fails, no check view lists a row, no notice is logged."""
    with caplog.at_level(logging.WARNING, logger="apb_catalog.source"):
        packaged = load_tables(DATA, {})
        both = load_tables(DATA, {"toy": TESTS / "toy_set"})
    assert caplog.records == []
    assert len(packaged.sets) == len(_read(DATA, "sets"))
    assert len(packaged.fields) == len(_read(DATA, "fields"))
    assert [row["set"] for row in both.sets][-1] == "toy"
    assert {row["writer"] for row in both.fields} == {"vendor", "app", "annotation"}


def test_the_format_version_is_the_schemas() -> None:
    """The ``format`` view holds the tables' format version."""
    assert catalog_version() == "0.37"


def test_consumer_references_belong_to_keys_and_mapping_notes_are_optional() -> None:
    tables = load_tables(DATA, {})
    assert all("evidence_url" not in field for field in tables.fields)
    assert any(field["basis"] is None for field in tables.fields)
    assert any(field["basis"] for field in tables.fields)
    for key in tables.keys:
        url = key["evidence_url"]
        if key["set"] == "alphapepttools":
            assert url and "/MannLabs/alphabase/" in url and "/psm_reader/keys.py#L" in url
        if key["set"] == "proteobench":
            assert url and "/apb-proteobench/" in url


def _read(folder: Path, table: str) -> Rows:
    with (folder / f"{table}.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _write(folder: Path, table: str, rows: Rows) -> None:
    with (folder / f"{table}.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _edit(match: Callable[[dict[str, str]], bool], **change: str) -> Break:
    """Change the first row that matches."""

    def apply(rows: Rows) -> None:
        next(row for row in rows if match(row)).update(change)

    return apply


def _add(row: Callable[[Rows], dict[str, str]]) -> Break:
    """Append one more row, built from the table's rows."""

    def apply(rows: Rows) -> None:
        rows.append(row(rows))

    return apply


def _extra_column(rows: Rows) -> None:
    for row in rows:
        row["extra"] = "x"


def _set(name: str) -> Callable[[dict[str, str]], bool]:
    return lambda row: row["set"] == name


def _vendor(slot: str) -> Callable[[dict[str, str]], bool]:
    """A field a vendor writes in one slot."""
    return lambda row: (
        row["location"].endswith(f"/{slot}")
        and not row["source"].startswith(("apb-", "annotation:"))
    )


def _app(row: dict[str, str]) -> bool:
    return row["source"].startswith("apb-fasta/")


def _annotation(row: dict[str, str]) -> bool:
    return row["source"].startswith("annotation:")


def _first(row: dict[str, str]) -> bool:
    return True


def _required(row: dict[str, str]) -> bool:
    return row["requirement"] != ""


VAR = _vendor("var")
LAYER = _vendor("layers")

BREAKS: list[tuple[str, str, Break, str]] = [
    ("prefix v", "sets", _edit(_set("abundance_alpha"), prefix="v"), "prefix_not_v"),
    ("prefix pattern", "sets", _edit(_set("abundance_alpha"), prefix="A-b"), "prefix_pattern"),
    (
        "prefix duplicate",
        "sets",
        _edit(_set("abundance_alpha"), prefix="c"),
        "UNIQUE constraint failed: sets.prefix",
    ),
    (
        "producer half filled",
        "sets",
        _edit(_set("abundance_alpha"), producer="x"),
        "producer_complete",
    ),
    (
        "producer without fields",
        "sets",
        _edit(_set("abundance_alpha"), producer="apb-x", requires="a.b", instruction="run x"),
        "check_producer_has_fields",
    ),
    (
        "key of unknown set",
        "keys",
        _add(lambda rows: {"set": "nope", "key": "k", "cv_accession": "", "definition": "d"}),
        r"foreign key keys\(set\) -> sets",
    ),
    (
        "key without location",
        "keys",
        _add(
            lambda rows: {
                "set": "abundance_alpha",
                "key": "lonely",
                "cv_accession": "",
                "definition": "d",
            }
        ),
        "check_key_has_location",
    ),
    (
        "key reference is not a web address",
        "keys",
        _edit(_first, evidence_url="file:///tmp/doc"),
        "key_reference",
    ),
    (
        "key empty definition",
        "keys",
        _edit(_set("abundance_alpha"), definition=""),
        "NOT NULL constraint failed: keys.definition",
    ),
    (
        "duplicate key",
        "keys",
        _add(lambda rows: dict(rows[0])),
        "UNIQUE constraint failed: keys.set, keys.key",
    ),
    (
        "location of unknown key",
        "key_locations",
        _add(
            lambda rows: {
                "set": "abundance_alpha",
                "key": "nope",
                "location": "protein/var",
                "requirement": "optional",
            }
        ),
        r"foreign key key_locations\(set, key\) -> keys",
    ),
    ("bad location slot", "key_locations", _edit(_first, location="protein/x"), "location_pattern"),
    (
        "location without slash",
        "key_locations",
        _edit(_first, location="protein"),
        "location_pattern",
    ),
    ("bad requirement", "key_locations", _edit(_required, requirement="must"), "requirement_level"),
    (
        "field maps key not at location",
        "fields",
        _edit(VAR, location="peptidoform_fragment/obs", name="-/x"),
        r"foreign key fields\(set, key, location\) -> key_locations",
    ),
    (
        "field of unknown key",
        "fields",
        _edit(_first, key="nope"),
        r"foreign key fields\(set, key, location\) -> key_locations",
    ),
    (
        "duplicate field",
        "fields",
        _add(lambda rows: dict(rows[0])),
        "UNIQUE constraint failed: fields.set, fields.source",
    ),
    ("source without version", "fields", _edit(_first, source="DIA-NN"), "source_pattern"),
    ("var name with table", "fields", _edit(VAR, name="T/x"), "name_by_slot"),
    ("layer name with column", "fields", _edit(LAYER, name="L/x"), "name_by_slot"),
    ("vendor level *", "fields", _edit(VAR, location="*/var"), "check_field_scope"),
    ("app version not *", "fields", _edit(_app, source="apb-fasta/1.0"), "check_field_scope"),
    ("vendor prefix name", "fields", _edit(VAR, name="-/Intens*"), "prefix_names_annotation_only"),
    ("annotation in var", "fields", _edit(_annotation, location="*/var"), "annotation_scope"),
    ("unknown version", "fields", _edit(VAR, source="DIA-NN/9.9"), "check_vendor_version"),
    ("unknown software", "fields", _edit(VAR, source="NoSuchTool/*"), "check_vendor_version"),
    ("open software -", "fields", _edit(VAR, source="-/*"), "nothing_open"),
    (
        "duplicate version",
        "versions",
        _add(lambda rows: dict(rows[0])),
        "UNIQUE constraint failed: versions.software, versions.version",
    ),
    ("header extra column", "versions", _extra_column, r"versions\.csv: the header .*'extra'"),
]


@pytest.mark.parametrize(
    ("table", "mutate", "message"),
    [pytest.param(table, mutate, message, id=name) for name, table, mutate, message in BREAKS],
)
def test_a_deliberate_break_is_caught_by_its_rule(
    tmp_path: Path, table: str, mutate: Break, message: str
) -> None:
    """Each break of the packaged tables is refused, naming the rule that catches it."""
    for found in DATA.glob("*.csv"):
        shutil.copy(found, tmp_path / found.name)
    rows = _read(tmp_path, table)
    mutate(rows)
    _write(tmp_path, table, rows)
    with pytest.raises(ValueError, match=message):
        load_tables(tmp_path, {})


def test_every_break_is_listed() -> None:
    """The 29 breaks of the schema draft, each by its own name."""
    assert len({name for name, *_ in BREAKS}) == len(BREAKS) == 29
