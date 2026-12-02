"""The command line lists the sets, checks the packaged rules against one, and prints one
as a table."""

from __future__ import annotations

import io
from pathlib import Path

import polars as pl
import pytest

from apb_catalog.api import rule_coverage
from apb_catalog.cli import app


def _run(*argv: str) -> object:
    return app(list(argv), exit_on_error=False, result_action="return_value")


def test_without_arguments_every_set_is_listed(
    toy_set: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """One line per set, packaged or plugin, saying whether it sets requirements."""
    assert _run() == 0
    output = capsys.readouterr().out
    assert f"{toy_set} (toy:): 22 entries, requirements" in output
    assert "confidence_alpha (c:): 26 entries, coverage only" in output


@pytest.fixture(autouse=True)
def wide_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """A terminal wide enough that no table cell wraps."""
    monkeypatch.setenv("COLUMNS", "200")


def _words(text: str) -> str:
    """The printed tables with every run of spaces and rules collapsed to one space."""
    return " ".join(text.replace("\u2500", " ").split())


def test_check_fails_when_a_level_misses_a_required_field(
    toy_set: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """FragPipe names no protein group, so the check exits 1."""
    assert _run("check", toy_set) == 1
    output = _words(capsys.readouterr().out)
    assert "FAIL FragPipe 22\u201323 peptidoform_ion group" in output
    assert "PASS DIA-NN 2.x peptidoform_ion" in output


def test_a_set_without_requirements_never_fails(capsys: pytest.CaptureFixture[str]) -> None:
    """Coverage-only sets list their levels without a verdict."""
    assert _run("check", "confidence_alpha") == 0
    assert "---- DIA-NN 2.x peptidoform_ion" in _words(capsys.readouterr().out)


def test_software_shows_every_field_and_its_column(
    toy_set: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """The vendor's own fields, their qualifiers, the app that writes one and what to run."""
    _run("check", toy_set, "fragpipe")
    output = _words(capsys.readouterr().out)
    assert "charge origin=vendor required Charge" in output
    assert "decoy origin=vendor optional apb_Decoy" in output
    assert "group required missing" in output
    assert "apb-fasta; run `apb-fasta verify-peptides`" in output
    assert "DIA-NN" not in output


def test_check_as_markdown_tables_each_rule_level(
    toy_set: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """One row per rule level, its missing fields sorted by requirement; the exit code stays."""
    assert _run("check", toy_set, "--format", "md") == 1
    output = capsys.readouterr().out
    assert output.startswith(
        f"# {toy_set}: coverage by APB2's packaged rules, failing on required\n"
    )
    assert "| FAIL | FragPipe | 22\u201323 | peptidoform_ion | `group` |" in output
    assert "| PASS | DIA-NN | 2.x | peptidoform_ion |  |  |  |" in output


def test_fail_on_recommended_fails_a_level_that_only_warned(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """FragPipe misses abundance_alpha's recommended intensity: WARN by default, FAIL here."""
    assert _run("check", "abundance_alpha", "--format", "md") == 0
    assert "| WARN | FragPipe | 22\u201323 | peptidoform_ion |" in capsys.readouterr().out
    assert _run("check", "abundance_alpha", "--fail-on", "recommended", "--format", "md") == 1
    output = capsys.readouterr().out
    assert "failing on recommended" in output
    assert "`apb-catalog check abundance_alpha --fail-on recommended --format md`" in output
    assert "| FAIL | FragPipe | 22\u201323 | peptidoform_ion |" in output


def test_check_as_tsv_is_one_long_table(tmp_path: Path) -> None:
    """A row per rule level and field, with present and the level's verdict under --fail-on."""
    path = tmp_path / "coverage.tsv"
    assert (
        _run(
            "check",
            "abundance_alpha",
            "--fail-on",
            "recommended",
            "--format",
            "tsv",
            "--output",
            str(path),
        )
        == 1
    )
    table = pl.read_csv(path, separator="\t", infer_schema=False)
    assert table.columns[:6] == [
        "set",
        "fail_on",
        "software",
        "version",
        "software_version_pattern",
        "level",
    ]
    assert {"key", "requirement", "name", "present", "verdict"} <= set(table.columns)
    fragpipe = table.filter((pl.col("software") == "FragPipe") & (pl.col("key") == "intensity"))
    assert fragpipe.select("fail_on", "present", "verdict").rows() == [
        ("recommended", "false", "fail")
    ]


def test_check_of_one_software_as_markdown_writes_its_fields(toy_set: str, tmp_path: Path) -> None:
    """With SOFTWARE and --output, one table of fields per level goes to the file."""
    page = tmp_path / "coverage.md"
    assert _run("check", toy_set, "fragpipe", "--format", "md", "--output", str(page)) == 1
    text = page.read_text(encoding="utf-8")
    assert "## FAIL FragPipe 22\u201323 peptidoform_ion" in text
    assert "| `charge` | origin=vendor | required | `Charge` |" in text
    assert "| `group` |  | required | missing |" in text


def test_the_long_table_names_who_supplies_each_field(
    toy_set: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """The vendor's column, a column APB2 computes, and one apb-fasta writes after conversion."""
    _run("check", toy_set, "fragpipe", "--format", "tsv")
    table = pl.read_csv(io.StringIO(capsys.readouterr().out), separator="\t", infer_schema=False)
    supplied = dict(table.select("name", "supplied_by").iter_rows())
    assert supplied["Charge"] == "quant software"
    assert supplied["ProForma_peptidoform"] == "apb2"
    assert supplied["fasta_matches_contaminant"] == "apb-fasta"
    assert table.filter(pl.col("key") == "group").get_column("supplied_by").to_list() == [None]


@pytest.fixture
def contaminant_required(toy_set: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """The toy set with ``contaminant`` required: DIA-NN has it only from apb-fasta."""
    coverage = rule_coverage(toy_set).with_columns(
        pl.when(pl.col("key") == "contaminant")
        .then(pl.lit("required"))
        .otherwise(pl.col("requirement"))
        .alias("requirement")
    )
    monkeypatch.setattr("apb_catalog.cli.rule_coverage", lambda _: coverage)
    return toy_set


def test_an_apps_field_counts_only_with_that_app(
    contaminant_required: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """apb-fasta's field is listed either way, and answers the term only under --with."""
    assert _run("check", contaminant_required, "dia-nn", "--format", "md") == 1
    default = capsys.readouterr().out
    assert "## FAIL DIA-NN 2.x peptidoform_ion" in default
    assert "`fasta_validation.fasta_matches_contaminant`" in default
    assert "do not count" in default
    assert (
        _run("check", contaminant_required, "dia-nn", "--with", "apb-fasta", "--format", "md") == 0
    )
    counted = capsys.readouterr().out
    assert "## PASS DIA-NN 2.x peptidoform_ion" in counted
    assert "--with apb-fasta --format md" in counted


def test_with_an_unknown_app_is_refused(toy_set: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run("check", toy_set, "--with", "apb-nothing") == 2
    assert "apps: apb-fasta" in capsys.readouterr().err


MEANING = ["software", "version", "level", "slot", "table", "name", "key", "kind"]


def test_meaning_prints_the_field_of_every_meaning_per_rule_level(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """One row per rule level and field, with its key, kind and the set's qualifiers as columns."""
    assert _run("meaning", "abundance_alpha") == 0
    lines = capsys.readouterr().out.splitlines()
    qualifiers = ["qualifier.normalization", "qualifier.aggregation", "qualifier.ms_level"]
    assert lines[0].split() == [*MEANING, *qualifiers, "producer"]
    row = ["DIA-NN", "2.x", "peptidoform_ion", "layers", "Precursor_Normalised"]
    expected = [*row, "intensity_norm_settings", "intensity", "run_setting", "none", "ms2"]
    assert expected in [line.split() for line in lines]


def test_meaning_writes_the_same_rows_as_csv(capsys: pytest.CaptureFixture[str]) -> None:
    """CSV has the text table's columns and one row per field of the rule check."""
    assert _run("meaning", "abundance_alpha", "--format", "csv") == 0
    table = pl.read_csv(io.StringIO(capsys.readouterr().out))
    assert table.columns == [
        *MEANING,
        "qualifier.normalization",
        "qualifier.aggregation",
        "qualifier.ms_level",
        "producer",
    ]
    assert table.height == rule_coverage("abundance_alpha").height


def test_meaning_narrows_to_one_software_version(capsys: pytest.CaptureFixture[str]) -> None:
    """``--software`` and ``--software-version`` keep the rule levels admitting that version."""
    argv = ("meaning", "abundance_alpha", "--software", "dia-nn", "--software-version", "2.6.0")
    assert _run(*argv, "--format", "csv") == 0
    table = pl.read_csv(io.StringIO(capsys.readouterr().out))
    assert set(table.get_column("version")) == {"2.x"}
    assert "Precursor_Quantity" in table.get_column("name").to_list()


def test_a_level_without_an_entry_names_none(capsys: pytest.CaptureFixture[str]) -> None:
    """A rule level the set has no entry for still gets a row, its name ``none``."""
    _run("meaning", "confidence_alpha", "--format", "csv")
    table = pl.read_csv(io.StringIO(capsys.readouterr().out))
    assert not table.filter(pl.col("name") == "none").is_empty()


def test_meaning_names_who_writes_a_field(toy_set: str, capsys: pytest.CaptureFixture[str]) -> None:
    """A field another package writes names its producer; the toy set's origin is a qualifier."""
    _run("meaning", toy_set, "--format", "csv")
    table = pl.read_csv(io.StringIO(capsys.readouterr().out))
    assert table.columns[-2:] == ["qualifier.origin", "producer"]
    found = table.filter(pl.col("name") == "fasta_matches_contaminant")
    assert set(found.get_column("table")) == {"fasta_validation"}
    assert set(found.get_column("producer")) == {"apb-fasta"}


@pytest.mark.parametrize(
    "argv",
    [("check", "nope"), ("check", "confidence_alpha", "nope"), ("meaning", "nope")],
)
def test_unknown_names_exit_2(argv: tuple[str, ...], capsys: pytest.CaptureFixture[str]) -> None:
    """An unknown set or software names what exists."""
    assert _run(*argv) == 2
    assert "confidence_alpha" in capsys.readouterr().err
