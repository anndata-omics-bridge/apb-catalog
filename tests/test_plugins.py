"""An installed package adds a set that answers like a packaged one."""

from __future__ import annotations

import logging
from importlib.metadata import EntryPoint, EntryPoints
from pathlib import Path

import polars as pl
import pytest

from apb_catalog.coverage import rule_coverage, sets
from apb_catalog.source import (
    PLUGIN_GROUP,
    catalog_version,
    load_set,
    plugin_folders,
    set_descriptions,
)
from tests.conftest import TESTS


def test_a_plugin_set_is_listed_with_the_packaged_ones(toy_set: str) -> None:
    """The overview counts its entries and reports its requirements."""
    listed = sets()
    assert listed.get_column("set").to_list() == [
        "abundance_alpha",
        "confidence_alpha",
        "proteobench",
        "alphapepttools",
        "apb_alpha",
        "obs_annotation_alpha",
        "fasta_peptides_alpha",
        "fasta_proteins_alpha",
        "chromatography_alpha",
        "identity_alpha",
        "evidence_alpha",
        toy_set,
    ]
    toy = listed.filter(pl.col("set") == toy_set).row(0, named=True)
    assert (toy["prefix"], toy["has_requirements"], toy["entries"]) == ("toy", True, 22)


def test_a_plugin_sets_requirements_judge_its_vendors_levels(toy_set: str) -> None:
    """DIA-NN supplies every required field; FragPipe names no protein group; a set with vendor
    entries reviews every packaged rule level, so a vendor it catalogs nothing of fails."""
    judged = (
        rule_coverage(toy_set)
        .filter(pl.col("verdict").is_not_null())
        .unique(["software", "software_version_pattern", "level"])
        .group_by("software")
        .agg(pl.col("verdict").unique().sort())
    )
    verdicts = dict(judged.iter_rows())
    assert (verdicts.pop("DIA-NN"), verdicts.pop("FragPipe")) == (["pass"], ["fail"])
    assert verdicts and all(found == ["fail"] for found in verdicts.values())


def test_a_plugin_set_brings_its_own_keys(toy_set: str) -> None:
    """Its prefix and keys are its own, under the packaged format version."""
    sources = load_set(toy_set)
    assert sources.vocabulary.prefix == "toy"
    assert [found.key for found in sources.keys] == [
        "charge",
        "group",
        "decoy",
        "contaminant",
        "peptidoform",
    ]
    assert sources.vocabulary_version == catalog_version()


def test_an_unknown_set_names_packaged_and_plugin_sets(toy_set: str) -> None:
    """Both kinds of set are offered."""
    with pytest.raises(ValueError, match=r"packaged: \[.*\], plugins: \['toy'\]"):
        load_set("nope")


def test_a_plugin_cannot_take_a_packaged_sets_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """A packaged set keeps its name."""
    monkeypatch.setattr(
        "apb_catalog.source._plugin_folders",
        lambda: {"confidence_alpha": TESTS / "toy_set"},
    )
    with pytest.raises(ValueError, match="names of packaged sets"):
        set_descriptions()


def test_an_entry_point_names_the_package_holding_the_set() -> None:
    """The entry point's value is an importable package; its folder holds the set."""
    folders = plugin_folders(EntryPoints([EntryPoint("toy", "tests", PLUGIN_GROUP)]))
    assert folders["toy"].joinpath("toy_set", "fields.csv").is_file()


def test_two_plugins_cannot_name_one_set() -> None:
    """Which one would answer is not guessed."""
    point = EntryPoint("toy", "tests", PLUGIN_GROUP)
    with pytest.raises(ValueError, match=r"several installed plugins .*\['toy'\]"):
        plugin_folders(EntryPoints([point, point]))


def _toy_folder(folder: Path, monkeypatch: pytest.MonkeyPatch, name: str) -> Path:
    """The toy set copied under another name and installed as the only plugin.

    A set loaded without error stays cached by name, so each test that loads one names its own.
    """
    folder.mkdir()
    for found in (TESTS / "toy_set").glob("*.csv"):
        text = found.read_text("utf-8").replace("\ntoy,", f"\n{name},")
        (folder / found.name).write_text(text, "utf-8")
    monkeypatch.setattr("apb_catalog.source._plugin_folders", lambda: {name: folder})
    return folder


def _toy_copy(
    folder: Path, monkeypatch: pytest.MonkeyPatch, name: str, table: str, row: str
) -> str:
    """The toy set copied under another name, with one more row in one table."""
    target = _toy_folder(folder, monkeypatch, name) / f"{table}.csv"
    target.write_text(f"{target.read_text('utf-8')}{name},{row}\n", "utf-8")
    return name


@pytest.mark.parametrize(
    ("name", "prefix", "message"),
    [
        ("prefix_vendor", "v", "CHECK constraint failed: prefix_not_v"),
        ("prefix_upper", "C", "CHECK constraint failed: prefix_pattern"),
        ("prefix_packaged", "c", "UNIQUE constraint failed: sets.prefix"),
    ],
)
def test_a_plugin_set_has_a_prefix_of_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, prefix: str, message: str
) -> None:
    """The vendor's ``v``, a prefix out of pattern and a packaged set's prefix: all refused, as
    the plugin set loads into one database with the packaged ones."""
    folder = tmp_path / "toy_set"
    folder.mkdir()
    for found in (TESTS / "toy_set").glob("*.csv"):
        text = found.read_text("utf-8").replace("\ntoy,toy,", f"\n{name},{prefix},")
        (folder / found.name).write_text(text.replace("\ntoy,", f"\n{name},"), "utf-8")
    monkeypatch.setattr("apb_catalog.source._plugin_folders", lambda: {name: folder})
    with pytest.raises(ValueError, match=message):
        load_set(name)


def test_a_key_location_exists_before_any_field_maps_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A key location no field maps yet loads with a notice, and its requirement still counts."""
    row = "group,peptidoform_ion/obs,recommended"
    name = _toy_copy(tmp_path / "toy_set", monkeypatch, "unmapped", "key_locations", row)
    with caplog.at_level(logging.WARNING, logger="apb_catalog.source"):
        found = load_set(name)
    assert "notice_unmapped_key_locations" in caplog.text
    assert "key=group, location=peptidoform_ion/obs" in caplog.text
    requirement = found.requirement_for("peptidoform_ion", "obs", "group")
    assert requirement is not None
    assert requirement.requirement == "recommended"


EXTRA = "DIA-NN/*,peptidoform_ion/var,-/Extra"


@pytest.mark.parametrize(
    ("table", "row", "message"),
    [
        ("sets", "again,Again.,Again.,tests,,,", "UNIQUE constraint failed: sets.set"),
        ("keys", "group,,Again.", r"UNIQUE constraint failed: keys.set, keys.key"),
        ("keys", "flavour,,", "NOT NULL constraint failed: keys.definition"),
        (
            "key_locations",
            "charge,peptidoform_ion/obs,always",
            "CHECK constraint failed: requirement_level",
        ),
        (
            "key_locations",
            "charge,peptidoform_ion/obsm,optional",
            "CHECK constraint failed: location_pattern",
        ),
        (
            "key_locations",
            "charm,peptidoform_ion/obs,optional",
            r"foreign key key_locations\(set, key\)",
        ),
        (
            "fields",
            "DIA-NN/*,peptidoform_ion/obs,-/Extra,group,Synthetic.,",
            r"foreign key fields\(set, key, location\) -> key_locations",
        ),
        (
            "fields",
            "DIA-NN/*,peptidoform_ion/var,-/Protein_Group,group,Again.,",
            "UNIQUE constraint failed: fields",
        ),
        ("fields", f"{EXTRA},group,,", "NOT NULL constraint failed: fields.basis"),
        ("fields", "DIA-NN/*,peptidoform_ion/var,Extra/-,group,Synthetic.,", "name_by_slot"),
        (
            "fields",
            "DIA-NN/9.9,peptidoform_ion/var,-/Extra,group,Synthetic.,",
            "check_vendor_version",
        ),
        (
            "fields",
            "apb-fasta/1.0,peptidoform_ion/varm,fasta_validation/x,contaminant,Synthetic.,",
            "check_field_scope",
        ),
        ("fields", f"{EXTRA}*,group,Synthetic.,", "prefix_names_annotation_only"),
    ],
)
def test_a_plugin_sets_rows_keep_the_schemas_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, table: str, row: str, message: str
) -> None:
    """A plugin row breaking a key, ``NOT NULL``, a named ``CHECK``, a foreign key or a check
    view of ``schema.sql`` is refused, with the rule's name."""
    name = _toy_copy(tmp_path / "toy_set", monkeypatch, "broken", table, row)
    with pytest.raises(ValueError, match=message):
        load_set(name)


def test_a_refused_row_names_its_file_and_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The error points at the CSV line, so the plugin's author can find the row."""
    row = "charge,peptidoform_ion/obs,always"
    name = _toy_copy(tmp_path / "toy_set", monkeypatch, "lined", "key_locations", row)
    with pytest.raises(ValueError, match=r"key_locations\.csv:8: CHECK constraint failed"):
        load_set(name)


def test_a_plugin_folder_holds_its_own_set_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A row of another set, even a packaged one, is refused: a plugin adds no keys to it."""
    folder = _toy_folder(tmp_path / "toy_set", monkeypatch, "stray")
    keys = folder / "keys.csv"
    keys.write_text(f"{keys.read_text('utf-8')}abundance_alpha,extra,,Extra.\n", "utf-8")
    with pytest.raises(ValueError, match=r"describes the sets \['stray', 'abundance_alpha'\]"):
        load_set("stray")


def test_a_header_names_its_tables_columns(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A ``sets.csv`` with a column the table lacks is refused, naming the columns."""
    folder = _toy_folder(tmp_path / "toy_set", monkeypatch, "headed")
    sets_csv = folder / "sets.csv"
    sets_csv.write_text(
        sets_csv.read_text("utf-8").replace(",instruction\n", ",instruction,kind_definition\n"),
        "utf-8",
    )
    with pytest.raises(ValueError, match=r"the header \[.*'kind_definition'\] is not the columns"):
        load_set("headed")


def test_a_set_declared_alone_loads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A set with only its ``sets.csv`` row, no keys or fields, is being planned: it loads, with
    no key and nothing to answer."""
    folder = tmp_path / "planned"
    folder.mkdir()
    (folder / "sets.csv").write_text(
        "set,prefix,definition,purpose,used_by,producer,requires,instruction\n"
        "planned,pl,Planned fields.,Planning.,tests,,,\n",
        "utf-8",
    )
    monkeypatch.setattr("apb_catalog.source._plugin_folders", lambda: {"planned": folder})
    found = load_set("planned")
    assert (found.keys, found.sources(), found.requirements) == ((), (), ())
