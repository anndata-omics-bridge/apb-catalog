"""Command line: list the sets, check the packaged APB2 rules against one, and print one as a
table across every quantification tool."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Annotated, Literal

import polars as pl
from apb2.api import FIXED_COLUMNS
from cyclopts import App, Parameter
from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text

from apb_catalog.api import catalog_table, rule_coverage, sets

app = App(
    name="apb-catalog",
    help="List APB catalog sets, check the packaged APB2 rules against one, and print one as a table",
    help_on_error=True,
)


@app.default
def overview() -> int:
    """List every set, its prefix, its entries, and whether it sets requirements."""
    for row in sets().iter_rows(named=True):
        checked = "requirements" if row["has_requirements"] else "coverage only"
        print(f"{row['set']} ({row['prefix']}:): {row['entries']} entries, {checked}")
        print(f"    {row['purpose']}")
    return 0


@app.command
def check(
    set_name: str,
    software: str | None = None,
    /,
    *,
    fail_on: Literal["required", "recommended", "optional"] = "required",
    with_apps: Annotated[tuple[str, ...], Parameter(name="--with")] = (),
    format: Literal["text", "md", "tsv"] = "text",
    output: Path | None = None,
) -> int:
    """Check every packaged rule level against SET_NAME; exit 1 when one fails.

    A level fails when it misses a field of the ``--fail-on`` requirement or a stricter one:
    by default a required field, with ``recommended`` a required or recommended one, with
    ``optional`` any. Below that, a missing recommended field warns. A field an app such as
    apb-fasta writes after conversion counts only when ``--with`` names that app; its rows are
    listed either way.

    One table row per rule level: FAIL, WARN or PASS and the fields it misses, by requirement;
    levels the set sets no requirements for are left out, and a set without any requirements
    shows ---- for every level. With SOFTWARE, one table per level of that software's rules,
    with every field and the column answering it. ``--format md`` writes the same tables as a
    Markdown page. ``--format tsv`` writes one long table for plotting: a row per rule level and
    field, with ``present``, ``supplied_by`` (quant software, apb2 or the app) and the level's
    ``verdict`` under ``--fail-on``. Written to standard output, or to ``--output``.
    """
    try:
        coverage = rule_coverage(set_name)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    if software is not None:
        known = sorted(set(coverage.get_column("software").to_list()))
        coverage = coverage.filter(pl.col("software").str.to_lowercase() == software.lower())
        if coverage.is_empty():
            print(
                f"{set_name} has no rule of {software!r}; software: {', '.join(known)}",
                file=sys.stderr,
            )
            return 2
    apps = set(coverage.get_column("producer").drop_nulls().to_list())
    unknown = sorted(set(with_apps) - apps)
    if unknown:
        print(
            f"{set_name} has no fields of {unknown}; apps: {', '.join(sorted(apps))}",
            file=sys.stderr,
        )
        return 2
    if coverage.get_column("verdict").is_not_null().any():
        coverage = coverage.filter(pl.col("verdict").is_not_null())
    coverage = coverage.with_columns(
        _supplied_by(coverage),
        (
            pl.col("name").is_not_null()
            & (pl.col("producer").is_null() | pl.col("producer").is_in(list(with_apps)))
        ).alias("counted"),
    )
    levels = list(coverage.group_by(["software", "version", "level"], maintain_order=True))
    verdicts = [_verdict(rows, fail_on) for _, rows in levels]
    if format == "tsv":
        _write(_long_table(set_name, fail_on, levels, verdicts).write_csv(separator="\t"), output)
    elif format == "md":
        _write(_markdown(set_name, software, fail_on, with_apps, levels, verdicts), output)
    elif output is None:
        _print_tables(Console(), software, levels, verdicts)
    else:
        with output.open("w", encoding="utf-8") as handle:
            _print_tables(Console(file=handle, width=200), software, levels, verdicts)
    return 1 if "FAIL" in verdicts else 0


def _write(page: str, output: Path | None) -> None:
    """Write PAGE to standard output, or to OUTPUT."""
    if output is None:
        sys.stdout.write(page)
    else:
        output.write_text(page, encoding="utf-8")


_REQUIREMENTS = ("required", "recommended", "optional")
_STYLES = {"FAIL": "bold red", "WARN": "yellow", "PASS": "green", "----": "dim"}
_MISSING_STYLES = {"required": "bold red", "recommended": "yellow", "optional": "dim"}

type Levels = list[tuple[tuple[object, ...], pl.DataFrame]]


def _print_tables(
    console: Console, software: str | None, levels: Levels, verdicts: list[str]
) -> None:
    """The check as terminal tables: one of rule levels, or with SOFTWARE one of fields per level."""
    if software is None:
        table = Table(box=box.SIMPLE_HEAD)
        for header in ("Verdict", "Software", "Version", "Level"):
            table.add_column(header, no_wrap=True)
        for requirement in _REQUIREMENTS:
            table.add_column(f"Missing {requirement}", style=_MISSING_STYLES[requirement])
        for ((name, version, level), rows), verdict in zip(levels, verdicts, strict=True):
            table.add_row(
                Text(verdict, style=_STYLES[verdict]),
                str(name),
                str(version),
                str(level),
                *(", ".join(keys) for keys in _missing(rows)),
            )
        console.print(table)
        return
    for ((name, version, level), rows), verdict in zip(levels, verdicts, strict=True):
        title = Text.assemble((verdict, _STYLES[verdict]), f"  {name} {version} {level}")
        table = Table(title=title, title_justify="left", box=box.SIMPLE_HEAD)
        for header in ("Field", "Qualifiers", "Requirement", "Column", "Supplied by"):
            table.add_column(header)
        for row in rows.iter_rows(named=True):
            key, qualifiers, requirement, column, notes = _field_cells(row)
            if column is None:
                cell = Text("missing", style=_MISSING_STYLES.get(requirement, "dim"))
            else:
                cell = Text.assemble(column, (f"  {notes}" if notes else "", "dim"))
            table.add_row(key, qualifiers, requirement, cell, row["supplied_by"] or "")
        console.print(table)


def _markdown(
    set_name: str,
    software: str | None,
    fail_on: str,
    with_apps: tuple[str, ...],
    levels: Levels,
    verdicts: list[str],
) -> str:
    """A Markdown page of the check: one table of rule levels, or one table of fields per level."""
    command = " ".join(
        [
            "apb-catalog check",
            set_name,
            *([software] if software else []),
            *([f"--fail-on {fail_on}"] if fail_on != "required" else []),
            *(f"--with {app_name}" for app_name in with_apps),
            "--format md",
        ]
    )
    failing = {
        "required": "a required field",
        "recommended": "a required or recommended field",
        "optional": "any field",
    }[fail_on]
    warning = " WARN: a recommended one;" if fail_on == "required" else ""
    lines = [
        f"# {set_name}: coverage by APB2's packaged rules, failing on {fail_on}",
        "",
        f"Written by `{command}`. FAIL: a rule level misses {failing};{warning} PASS: none;"
        " ----: the set states no requirements."
        + (
            f" Fields {', '.join(with_apps)} writes after conversion count."
            if with_apps
            else " Fields an app writes after conversion are listed but do not count."
        ),
        "",
    ]
    if software is None:
        lines += [
            "| Verdict | Software | Version | Level | Missing required | Missing recommended"
            " | Missing optional |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for ((name, version, level), rows), verdict in zip(levels, verdicts, strict=True):
            cells = [", ".join(f"`{key}`" for key in keys) for keys in _missing(rows)]
            lines.append(_row([verdict, str(name), str(version), str(level), *cells]))
        return "\n".join(lines) + "\n"
    for ((name, version, level), rows), verdict in zip(levels, verdicts, strict=True):
        lines += [
            f"## {verdict} {name} {version} {level}",
            "",
            "| Field | Qualifiers | Requirement | Column | Supplied by |",
            "| --- | --- | --- | --- | --- |",
        ]
        for row in rows.iter_rows(named=True):
            key, qualifiers, requirement, column, notes = _field_cells(row)
            cell = "missing" if column is None else f"`{column}`" + (f" ({notes})" if notes else "")
            key_cell = f"`{key}`" if row["key"] else key
            lines.append(_row([key_cell, qualifiers, requirement, cell, row["supplied_by"] or ""]))
        lines.append("")
    return "\n".join(lines)


def _long_table(set_name: str, fail_on: str, levels: Levels, verdicts: list[str]) -> pl.DataFrame:
    """One row per rule level and field: the coverage columns, whether the field is present, and
    who supplies it, whether it counts toward the verdict, and the level's verdict (fail, warn,
    pass; empty for a set without requirements)."""
    labels = {"FAIL": "fail", "WARN": "warn", "PASS": "pass", "----": None}
    frames = [
        rows.drop("verdict").with_columns(
            pl.lit(set_name).alias("set"),
            pl.lit(fail_on).alias("fail_on"),
            pl.col("name").is_not_null().alias("present"),
            pl.lit(labels[verdict], dtype=pl.String).alias("verdict"),
        )
        for (_, rows), verdict in zip(levels, verdicts, strict=True)
    ]
    table = pl.concat(frames)
    first = ["set", "fail_on", "software", "version", "software_version_pattern", "level"]
    return table.select(*first, pl.exclude(first))


def _verdict(rows: pl.DataFrame, fail_on: str) -> str:
    """FAIL when the level misses a field of FAIL_ON or a stricter requirement; WARN when it
    misses a recommended one below that; ---- for a set without requirements."""
    if rows.get_column("verdict")[0] is None:
        return "----"
    failing = set(_REQUIREMENTS[: _REQUIREMENTS.index(fail_on) + 1])
    missing = {
        requirement for keys, requirement in zip(_missing(rows), _REQUIREMENTS, strict=True) if keys
    }
    if missing & failing:
        return "FAIL"
    return "WARN" if "recommended" in missing else "PASS"


def _missing(rows: pl.DataFrame) -> list[list[str]]:
    """The keys a rule level lacks, one list per requirement, strictest first: a key no counted
    field answers."""
    missing = (
        rows.filter(pl.col("requirement").is_not_null())
        .group_by("key", "requirement", maintain_order=True)
        .agg(pl.col("counted").any())
        .filter(~pl.col("counted"))
    )
    return [
        missing.filter(pl.col("requirement") == requirement).get_column("key").to_list()
        for requirement in _REQUIREMENTS
    ]


def _supplied_by(coverage: pl.DataFrame) -> pl.Expr:
    """Who writes each field: the app that writes it after conversion, apb2 for a column APB2
    computes (the set's ``origin`` qualifier says so, or one of APB2's fixed columns), else the
    quant software; null for a missing field."""
    computed = (
        pl.col("qualifier.origin") == "apb2"
        if "qualifier.origin" in coverage.columns
        else pl.col("name").is_in(sorted(FIXED_COLUMNS))
    )
    return (
        pl.when(pl.col("name").is_null())
        .then(None)
        .when(pl.col("producer").is_not_null())
        .then(pl.col("producer"))
        .when(computed)
        .then(pl.lit("apb2"))
        .otherwise(pl.lit("quant software"))
        .alias("supplied_by")
    )


def _field_cells(row: dict[str, object]) -> tuple[str, str, str, str | None, str]:
    """Key, qualifiers, requirement, the column answering it (None when missing) and notes."""
    if row["key"] is None:
        return "no cataloged field", "", "", "", ""
    qualifiers = ", ".join(
        sorted(
            f"{name.removeprefix('qualifier.')}={value}"
            for name, value in row.items()
            if name.startswith("qualifier.") and value is not None
        )
    )
    requirement = str(row["requirement"] or "")
    if row["name"] is None:
        return str(row["key"]), qualifiers, requirement, None, ""
    column = f"{row['table']}.{row['name']}" if row["table"] else str(row["name"])
    notes = "; ".join(str(note) for note in (row["producer"], row["needs"]) if note)
    return str(row["key"]), qualifiers, requirement, column, notes


def _row(cells: list[str]) -> str:
    return "| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |"


@app.command
def meaning(
    set_name: str,
    /,
    *,
    software: str | None = None,
    software_version: str | None = None,
    format: Literal["text", "csv"] = "text",
) -> int:
    """Print SET_NAME as one table: the field holding each cataloged meaning per rule level.

    One row per packaged rule level and field: software, version label, level, slot, varm table,
    name (``none`` where the level has no field for it), key, kind, one ``qualifier.<name>``
    column per other qualifier of the set, and the app that writes the field, if any. With
    ``--software`` and ``--software-version``, only the rule levels whose version pattern
    admits that version. With ``--format csv``, the same rows as CSV.
    """
    if (software is None) != (software_version is None):
        print("--software and --software-version go together", file=sys.stderr)
        return 2
    try:
        coverage = rule_coverage(set_name)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    if software is not None and software_version is not None:
        coverage = coverage.filter(
            (pl.col("software").str.to_lowercase() == software.lower())
            & pl.lit(software_version).str.contains(pl.col("software_version_pattern"))
        )
        if coverage.is_empty():
            print(
                f"no packaged {software} rule admits version {software_version!r}", file=sys.stderr
            )
            return 2
    table = _meanings(coverage)
    if format == "csv":
        sys.stdout.write(table.write_csv())
    else:
        print(_aligned(table))
    return 0


@app.command
def table(set_name: str | None = None, /, *, output: Path | None = None) -> int:
    """Write the whole catalog, or SET_NAME alone, as one long CSV table.

    One row per entry and software version it applies to: set, source, version, software version
    pattern, level, slot, table, name, key, kind, one ``qualifier.<name>`` column per other
    qualifier, requirement and entry id. Written to standard output, or to ``--output``.
    """
    try:
        rows = catalog_table(set_name)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    if output is None:
        sys.stdout.write(rows.write_csv())
    else:
        rows.write_csv(output)
    return 0


def _meanings(coverage: pl.DataFrame) -> pl.DataFrame:
    """Software, version, level, slot, table, name, key and kind, one column per other
    qualifier, then the app that writes the field."""
    qualifiers = [name for name in coverage.columns if name.startswith("qualifier.")]
    return coverage.select(
        "software",
        "version",
        "level",
        "slot",
        "table",
        pl.col("name").fill_null("none"),
        "key",
        "kind",
        *qualifiers,
        "producer",
    )


def _aligned(table: pl.DataFrame) -> str:
    """Header and rows, each column padded to its widest cell; null cells stay empty."""
    rows = [table.columns] + [
        ["" if cell is None else str(cell) for cell in row] for row in table.iter_rows()
    ]
    widths = [max(len(row[index]) for row in rows) for index in range(table.width)]
    return "\n".join(
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        for row in rows
    )


def main() -> int:
    """Run the console application."""
    result = app()
    return int(result) if result is not None else 0


if __name__ == "__main__":
    sys.exit(main())
