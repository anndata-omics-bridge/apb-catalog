"""Reviewed meanings of retained APB fields, per vendor and software version."""

from __future__ import annotations

import csv
import io
import logging
import sqlite3
from collections import Counter
from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass
from functools import cache
from importlib import resources
from importlib.metadata import EntryPoints, entry_points
from importlib.resources.abc import Traversable
from typing import Literal, cast

from pydantic import model_validator

from apb_catalog.rules import (
    ANY,
    Address,
    Location,
    entry_id,
    rule_levels,
    version_patterns,
)
from apb_catalog.vocabulary import FrozenModel, SetVocabulary

type Requirement = Literal["required", "recommended", "optional"]
type Convention = Literal["sdrf", "prolfquapp"]

logger = logging.getLogger(__name__)

READS: dict[Location, tuple[Location, ...]] = {
    "obs": ("obs",),
    "layers": ("layers",),
    "var": ("var", "varm"),
    "varm": ("varm",),
}
"""The locations a request reads: ``var`` and ``varm`` both hold one value per feature."""


class Reference(FrozenModel):
    """Where one field lives in an APB result: by its APB output name or a prefix.

    A ``varm`` field also names its feature-aligned table. An ``obs`` field of a sample
    annotation is named by the prefix of its column name and bound to the column a level holds
    before it answers.
    """

    level: str
    location: Location
    name: str | None = None
    table: str | None = None
    prefix: str | None = None

    @model_validator(mode="after")
    def _one_way_to_name(self) -> Reference:
        if (self.location == "varm") != (self.table is not None):
            raise ValueError("a reference names a table exactly when it lives in varm")
        if (self.name is None) == (self.prefix is None):
            raise ValueError("a reference gives exactly one of name or prefix")
        if self.prefix is not None and self.location != "obs":
            raise ValueError("a prefix names an obs column")
        return self

    def address(self) -> Address:
        """The location, varm table and name a level's retained fields are indexed by."""
        if self.name is None:
            raise ValueError(f"{self} is not bound to a column")
        return (self.location, self.table, self.name)

    def bound(self, name: str, /) -> Reference:
        """This reference with the column it names on one level."""
        return Reference(level=self.level, location=self.location, name=name, table=self.table)


class Evidence(FrozenModel):
    """Why a reviewer assigned an entry's meaning."""

    basis: str
    source: str | None = None


class SourceEntry(FrozenModel):
    """The reviewed meaning of one retained field for the listed software version patterns.

    ``key`` is the access key the entry answers.
    """

    entry_id: str
    software_version_pattern: tuple[str, ...]
    reference: Reference
    key: str
    evidence: Evidence

    @property
    def source(self) -> str:
        """Who the entry comes from: the software, an app, or ``annotation:<convention>``, the
        first field of its id ``<source>/<version>/<level>/<slot>/<layer or table>/<column>``; one id
        with two keys is two entries."""
        return self.entry_id.partition("/")[0]

    def on(self, level: str, /) -> SourceEntry | None:
        """This entry on one level: itself, an entry of every level (``*``) taking that level in
        its reference and id, or ``None`` on another level."""
        if self.reference.level == level:
            return self
        if self.reference.level != ANY:
            return None
        source, version, _, rest = self.entry_id.split("/", 3)
        return self.model_copy(
            update={
                "entry_id": f"{source}/{version}/{level}/{rest}",
                "reference": self.reference.model_copy(update={"level": level}),
            }
        )

    def bound(self, name: str, /) -> SourceEntry:
        """This entry bound to one level's column: its reference and the column of its id."""
        return self.model_copy(
            update={
                "entry_id": f"{self.entry_id.rpartition('/')[0]}/{name}",
                "reference": self.reference.bound(name),
            }
        )


class Key(FrozenModel):
    """One access key of a set: the name callers ask by, what it means, and its
    controlled-vocabulary accessions."""

    key: str
    definition: str
    cv_accession: tuple[str, ...] = ()
    evidence_url: str | None = None


class RuleVariant(FrozenModel):
    """One packaged rule level: a level APB2 converts for one software version pattern."""

    level: str
    software_version_pattern: str


class VendorEntries(FrozenModel):
    """Every reviewed rule variant of one vendor and the entries one consumer needs from it.

    An entry's level and versions are a rule variant of the vendor's: one a packaged entry
    names.
    """

    software_name: str
    variants: tuple[RuleVariant, ...]
    entries: tuple[SourceEntry, ...]

    @model_validator(mode="after")
    def _declared(self) -> VendorEntries:
        declared = {(variant.software_version_pattern, variant.level) for variant in self.variants}
        for entry in self.entries:
            undeclared = {
                (pattern, entry.reference.level) for pattern in entry.software_version_pattern
            } - declared
            if undeclared:
                raise ValueError(f"{self.software_name}: {entry.reference} uses {undeclared}")
        return self

    @property
    def label(self) -> str:
        """Who the entries come from: the vendor."""
        return self.software_name

    def entries_for(self, variant: RuleVariant, /) -> tuple[SourceEntry, ...]:
        """Return the entries reviewed for one of this vendor's rule variants."""
        return tuple(
            entry
            for entry in self.entries
            if variant.software_version_pattern in entry.software_version_pattern
            and entry.reference.level == variant.level
        )


class ProducerEntries(FrozenModel):
    """Fields an app such as apb-fasta writes after conversion, on every software's level.

    ``requires`` is the metadata path that records the app's run. Until a required run is
    recorded, its entries are pending and ``instruction`` says what to run.
    """

    producer: str
    requires: tuple[str, ...] = ()
    instruction: str | None = None
    entries: tuple[SourceEntry, ...]

    @property
    def label(self) -> str:
        """Who the entries come from: the app."""
        return self.producer

    def entries_on(self, level: str) -> tuple[SourceEntry, ...]:
        """Return the entries this producer supplies on one level, those of every level included."""
        return tuple(found for entry in self.entries if (found := entry.on(level)) is not None)

    def ran(self, metadata: Mapping[str, object]) -> bool:
        """Whether a result's metadata records this producer's run."""
        section: Mapping[str, object] = metadata
        for depth, key in enumerate(self.requires):
            if key not in section:
                return False
            if depth == len(self.requires) - 1:
                break
            child = section[key]
            if not isinstance(child, dict):
                return False
            section = cast(dict[str, object], child)
        return True

    def pending_reason(self) -> str:
        """Why an entry of this producer cannot answer yet, and what to run."""
        return f"{self.producer} has not run on this result; {self.instruction}"


class AnnotationEntries(FrozenModel):
    """Sample-annotation fields of one annotation convention, found by column-name prefix.

    APB2 keeps an annotation's columns in each level's ``obs`` under sanitized header names and
    records the convention it read (``sdrf`` or ``prolfquapp``) in the result's metadata; the
    entries apply to a result whose metadata records this convention.
    """

    convention: Convention
    entries: tuple[SourceEntry, ...]

    @property
    def label(self) -> str:
        """Who the entries come from: ``annotation:<convention>``."""
        return f"annotation:{self.convention}"

    def applies(self, metadata: Mapping[str, object], /) -> bool:
        """Whether a result's metadata records this annotation convention."""
        return self.convention in metadata

    def entries_on(self, level: str) -> tuple[SourceEntry, ...]:
        """Return the entries this convention supplies on one level, those of every level
        included."""
        return tuple(found for entry in self.entries if (found := entry.on(level)) is not None)


class RequirementRow(FrozenModel):
    """How strongly a consumer needs one meaning on one level: a field location and a key."""

    level: str
    location: Location
    key: str
    requirement: Requirement

    def describes(self, entry: SourceEntry, /) -> bool:
        """Whether an entry on this row's level answers the row."""
        return (
            entry.reference.level in (self.level, ANY)
            and entry.reference.location in READS[self.location]
            and entry.key == self.key
        )

    def asked(self, level: str, location: Location, key: str | None) -> bool:
        """Whether a request on one level and location asks for this row's key."""
        return level == self.level and location == self.location and key == self.key


type Requirements = tuple[RequirementRow, ...]


@dataclass(frozen=True, slots=True)
class ReviewedRule:
    """The vendor entries and rule variant one software version's level was reviewed as."""

    vendor: VendorEntries
    variant: RuleVariant

    def entries(self) -> tuple[SourceEntry, ...]:
        """Return the entries reviewed for this rule variant."""
        return self.vendor.entries_for(self.variant)


class LoadedSet:
    """One set's vendor entries, indexed by software and version.

    ``producers`` hold the fields apps write after conversion and ``annotations`` the
    sample-annotation fields; both apply to every software version. A set made only of them has no vendor entries and needs
    no review. ``requirements`` are the consumer's requirement rows; a set without them is
    checked for coverage only. ``keys`` are the set's access keys; each entry has exactly one.
    """

    __slots__ = (
        "_by_key",
        "_by_version",
        "annotations",
        "description",
        "keys",
        "producers",
        "requirements",
        "vendors",
        "vocabulary",
        "vocabulary_version",
    )

    def __init__(
        self,
        vocabulary: SetVocabulary,
        vocabulary_version: str,
        vendors: tuple[VendorEntries, ...],
        description: SetDescription,
        producers: tuple[ProducerEntries, ...] = (),
        annotations: tuple[AnnotationEntries, ...] = (),
        requirements: Requirements = (),
        keys: tuple[Key, ...] = (),
    ) -> None:
        self.vocabulary = vocabulary
        self.vocabulary_version = vocabulary_version
        self.description = description
        self.vendors = vendors
        self.producers = producers
        self.annotations = annotations
        self.requirements = requirements
        self.keys = keys
        self._by_key = {found.key: found for found in keys}
        self._by_version: dict[tuple[str, str, str], ReviewedRule] = {}
        for vendor in vendors:
            for variant in vendor.variants:
                key = (vendor.software_name, variant.software_version_pattern, variant.level)
                if key in self._by_version:
                    raise ValueError(f"{' '.join(key)} is reviewed more than once")
                self._by_version[key] = ReviewedRule(vendor, variant)

    def sources(self) -> tuple[VendorEntries | ProducerEntries | AnnotationEntries, ...]:
        """Every source of the set: vendors, producers and annotations."""
        return (*self.vendors, *self.producers, *self.annotations)

    @property
    def needs_review(self) -> bool:
        """Whether a level answers only once vendor entries reviewed its rule."""
        return bool(self.vendors)

    def reviewed(
        self, software_name: str, software_version_pattern: str, level: str
    ) -> ReviewedRule | None:
        """Return the rule reviewed for one software version's level, or ``None`` if none was."""
        return self._by_version.get((software_name, software_version_pattern, level))

    def key(self, name: str, /) -> Key:
        """Return one of the set's access keys.

        Raises:
            ValueError: The set has no such key.
        """
        if name not in self._by_key:
            raise ValueError(f"unknown key {name!r}; keys: {sorted(self._by_key)}")
        return self._by_key[name]

    def has_key(self, name: str, /) -> bool:
        """Whether the set has this key."""
        return name in self._by_key

    def requirement_for(
        self, level: str, location: Location, key: str | None
    ) -> RequirementRow | None:
        """Return the requirement row a request asks for, if any."""
        return next((row for row in self.requirements if row.asked(level, location, key)), None)


class SetDescription(FrozenModel):
    """What one set holds and who uses it."""

    purpose: str
    used_by: tuple[str, ...]


SCHEMA = "schema.sql"
"""The one description of the catalog tables, in the data folder: their columns, the rules on
them and the format version. Each table is a CSV file of its name."""

type Row = dict[str, str | None]
"""One row read back from the catalog database; an empty CSV cell is ``None``."""


def _data() -> Traversable:
    return resources.files("apb_catalog").joinpath("data")


@cache
def _schema() -> str:
    return _data().joinpath(SCHEMA).read_text("utf-8")


def _database() -> sqlite3.Connection:
    """An empty in-memory database of the catalog tables, built by ``schema.sql``."""
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(_schema())
    return connection


@cache
def catalog_version() -> str:
    """The format version of the catalog tables, as the ``format`` view of ``schema.sql``
    records it."""
    with closing(_database()) as connection:
        return str(connection.execute("SELECT version FROM format").fetchone()[0])


@cache
def catalog_tables() -> tuple[str, ...]:
    """The tables ``schema.sql`` declares, in its order."""
    with closing(_database()) as connection:
        query = "SELECT name FROM sqlite_schema WHERE type = 'table' ORDER BY rowid"
        return tuple(str(row[0]) for row in connection.execute(query))


@dataclass(frozen=True, slots=True)
class Tables:
    """The checked rows of every set: its row of ``sets``, its keys, the key locations it
    states a requirement for, and its fields with who writes each (``writer``: vendor, app or
    annotation), each in CSV order."""

    sets: tuple[Row, ...]
    keys: tuple[Row, ...]
    requirements: tuple[Row, ...]
    fields: tuple[Row, ...]


_FIELDS = """
SELECT f."set", f.source, f.software, f.version, f.location, f.name, f."key", f.basis,
       k.definition AS key_definition, w.writer
FROM fields f
JOIN keys k USING ("set", "key")
JOIN field_writers w USING ("set", source, location, name, "key")
ORDER BY f.rowid
"""


def load_tables(packaged: Traversable, plugins: Mapping[str, Traversable]) -> Tables:
    """Load the packaged folder's tables and every plugin folder's into one in-memory database
    built by ``schema.sql``, check them there, and read them back.

    Each CSV header must name its table's columns. Rows go in with empty cells as ``NULL``; a row
    breaking ``NOT NULL``, a key or a named ``CHECK`` is refused. Then every foreign key must
    find its row and every ``check_*`` view must be empty; a ``notice_*`` view's rows are logged
    as warnings. A plugin folder holds the rows of its own set alone; a table without a ``set``
    column, ``versions``, is the packaged folder's.

    Raises:
        ValueError: A plugin folder holds rows of another set, or the tables break a rule; every
            problem is listed, with its CSV line where it has one and the rule's name.
    """
    with closing(_database()) as connection:
        folders: list[tuple[str | None, Traversable]] = [(None, packaged), *plugins.items()]
        read = {
            (name, table): _csv(folder, table)
            for name, folder in folders
            for table in catalog_tables()
            if name is None or "set" in _columns(connection, table)
        }
        for name in plugins:
            described = list(
                dict.fromkeys(
                    found
                    for table in catalog_tables()
                    if (name, table) in read
                    for found in _sets_named(read[(name, table)])
                )
            )
            if described != [name]:
                raise ValueError(f"the plugin folder of {name!r} describes the sets {described}")
        lines: dict[tuple[str, int], str] = {}
        errors = [
            error
            for (_, table), found in read.items()
            for error in _insert(connection, table, found, lines)
        ]
        if errors:
            raise ValueError("\n".join(errors))
        errors = [*_foreign_keys(connection, lines), *_views(connection, "check_")]
        if errors:
            raise ValueError("\n".join(errors))
        for notice in _views(connection, "notice_"):
            logger.warning("%s", notice)
        return Tables(
            sets=_select(connection, "SELECT * FROM sets ORDER BY rowid"),
            keys=_select(connection, "SELECT * FROM keys ORDER BY rowid"),
            requirements=_select(
                connection,
                'SELECT "set", "key", level, slot, requirement FROM key_locations '
                "WHERE requirement IS NOT NULL ORDER BY rowid",
            ),
            fields=_select(connection, _FIELDS),
        )


type _Csv = tuple[str, list[str], list[tuple[int, list[str]]]]
"""A CSV file's path, header, and rows with their line numbers."""


def _csv(folder: Traversable, table: str) -> _Csv:
    """One table's CSV file in a folder; no header and no rows when the folder has none."""
    path = folder.joinpath(f"{table}.csv")
    if not path.is_file():
        return str(path), [], []
    reader = csv.reader(io.StringIO(path.read_text("utf-8")))
    header = next(reader, [])
    return str(path), header, [(reader.line_num, row) for row in reader if row]


def _sets_named(found: _Csv) -> list[str]:
    """The set each row of a CSV file names, in its ``set`` column."""
    _, header, rows = found
    if "set" not in header:
        return []
    column = header.index("set")
    return [row[column] for _, row in rows if len(row) > column]


def _columns(connection: sqlite3.Connection, table: str) -> list[str]:
    """A table's CSV columns: ``PRAGMA table_info`` leaves the generated ones out."""
    return [str(row["name"]) for row in connection.execute(f'PRAGMA table_info("{table}")')]


def _insert(
    connection: sqlite3.Connection, table: str, found: _Csv, lines: dict[tuple[str, int], str]
) -> list[str]:
    """Insert one CSV file's rows, recording where each came from; what was refused, and why."""
    path, header, rows = found
    if not rows and not header:
        return []
    columns = _columns(connection, table)
    if header != columns:
        return [f"{path}: the header {header} is not the columns of {table}, {columns}"]
    names = ", ".join(f'"{column}"' for column in columns)
    insert = f'INSERT INTO "{table}" ({names}) VALUES ({", ".join("?" * len(columns))})'
    refused: list[str] = []
    for line, row in rows:
        where = f"{path}:{line}"
        if len(row) != len(columns):
            refused.append(f"{where}: {len(row)} cells, not the {len(columns)} of the header")
            continue
        try:
            cursor = connection.execute(insert, [cell or None for cell in row])
        except sqlite3.IntegrityError as error:
            refused.append(f"{where}: {error}")
            continue
        lines[(table, cursor.lastrowid or 0)] = where
    return refused


def _foreign_keys(
    connection: sqlite3.Connection, lines: Mapping[tuple[str, int], str]
) -> list[str]:
    """Every row whose foreign key finds no row, where it came from and the key it breaks."""
    found: list[str] = []
    for table, rowid, parent, key in connection.execute("PRAGMA foreign_key_check"):
        columns = [
            str(row["from"])
            for row in connection.execute(f'PRAGMA foreign_key_list("{table}")')
            if row["id"] == key
        ]
        found.append(
            f"{lines[(table, rowid)]}: foreign key {table}({', '.join(columns)}) -> {parent} "
            "finds no row"
        )
    return found


def _views(connection: sqlite3.Connection, prefix: str) -> list[str]:
    """Every row of the views whose name starts with ``prefix``, each named by its view."""
    query = "SELECT name FROM sqlite_schema WHERE type = 'view' ORDER BY rowid"
    views = [str(row[0]) for row in connection.execute(query) if str(row[0]).startswith(prefix)]
    return [
        f"{view}: " + ", ".join(f"{column}={value}" for column, value in dict(row).items())
        for view in views
        for row in connection.execute(f'SELECT * FROM "{view}"')
    ]


def _select(connection: sqlite3.Connection, query: str) -> tuple[Row, ...]:
    return tuple(cast(Row, dict(row)) for row in connection.execute(query))


def _load(tables: Tables, name: str) -> LoadedSet:
    """One set from the checked tables: its sets row, keys, requirements, and its fields as
    vendor, app and annotation entries.

    A vendor entry's version is a label of ``versions.csv``, or ``*`` for every version; such a
    set reviews every level the packaged entries name for each version. The set's producer, the
    app its ``sets`` row names, writes the app entries; app and ``annotation:<convention>``
    entries apply to every software version.
    """
    head = next(row for row in tables.sets if row["set"] == name)
    keys = tuple(
        Key(
            key=_text(row, "key"),
            definition=_text(row, "definition"),
            evidence_url=row["evidence_url"],
            cv_accession=tuple(_text(row, "cv_accession").split(";"))
            if row["cv_accession"]
            else (),
        )
        for row in tables.keys
        if row["set"] == name
    )
    requirements = tuple(
        RequirementRow.model_validate(
            {
                "level": row["level"],
                "location": row["slot"],
                "key": row["key"],
                "requirement": row["requirement"],
            }
        )
        for row in tables.requirements
        if row["set"] == name
    )
    by_writer: dict[str, dict[str, list[SourceEntry]]] = {
        "vendor": {},
        "app": {},
        "annotation": {},
    }
    for row in tables.fields:
        if row["set"] == name:
            writer = by_writer[_text(row, "writer")]
            writer.setdefault(_text(row, "software"), []).append(_entry(row))
    producers = tuple(
        ProducerEntries(
            producer=software,
            requires=tuple(_text(head, "requires").split(".")),
            instruction=head["instruction"],
            entries=tuple(entries),
        )
        for software, entries in by_writer["app"].items()
    )
    annotations = tuple(
        AnnotationEntries.model_validate(
            {"convention": software.partition(":")[2], "entries": entries}
        )
        for software, entries in by_writer["annotation"].items()
    )
    return LoadedSet(
        SetVocabulary(prefix=_text(head, "prefix"), definition=_text(head, "definition")),
        catalog_version(),
        _vendors(name, by_writer["vendor"]),
        _description(head),
        producers,
        annotations,
        requirements,
        keys,
    )


def _text(row: Row, column: str) -> str:
    """A column ``schema.sql`` declares ``NOT NULL``, or one the row's rules fill."""
    return cast(str, row[column])


def _description(head: Row) -> SetDescription:
    """What a set holds and who uses it, from its ``sets`` row."""
    return SetDescription(
        purpose=_text(head, "purpose"), used_by=tuple(_text(head, "used_by").split(";"))
    )


def _entry(row: Row) -> SourceEntry:
    """One entry from its ``fields`` row; its id is the row's source, location and name joined
    by ``/``."""
    text = f"{row['source']}/{row['location']}/{row['name']}"
    named = entry_id(text)
    prefix = named.name.removesuffix("*") if named.name.endswith("*") else None
    reference = Reference(
        level=named.level,
        location=named.attribute,
        table=named.table,
        name=None if prefix is not None else named.name,
        prefix=prefix,
    )
    return SourceEntry(
        entry_id=text,
        software_version_pattern=version_patterns(named.source, named.version),
        reference=reference,
        key=_text(row, "key"),
        # Snapshot 0.11 requires a basis even when the mapping needs no special explanation.
        evidence=Evidence(basis=row["basis"] or _text(row, "key_definition")),
    )


def _vendors(name: str, entries: Mapping[str, list[SourceEntry]]) -> tuple[VendorEntries, ...]:
    """One vendor's entries per software of ``versions.csv``, each reviewing every level the packaged
    entries name for its versions, when the set has vendor entries; none otherwise."""
    if not entries:
        return ()
    variants: dict[str, list[RuleVariant]] = {}
    for found in rule_levels():
        variants.setdefault(found.software_name, []).append(
            RuleVariant(level=found.level, software_version_pattern=found.software_version_pattern)
        )
    unknown = sorted(set(entries) - set(variants))
    if unknown:
        raise ValueError(f"{name}: no packaged rule declares the software {unknown}")
    return tuple(
        VendorEntries(
            software_name=software,
            variants=tuple(found),
            entries=tuple(entries.get(software, ())),
        )
        for software, found in variants.items()
    )


type _Plugins = tuple[tuple[str, Traversable], ...]


@cache
def _tables(plugins: _Plugins) -> Tables:
    """The packaged tables and these plugin folders', loaded into one database and checked."""
    return load_tables(_data(), dict(plugins))


@cache
def packaged_descriptions() -> dict[str, SetDescription]:
    """Return every packaged set's description, by set name."""
    return {_text(row, "set"): _description(row) for row in _tables(()).sets}


@cache
def packaged_set(name: str, /) -> LoadedSet:
    """Load one packaged set from the checked packaged tables."""
    descriptions = packaged_descriptions()
    if name not in descriptions:
        raise ValueError(f"unknown set {name!r}; packaged: {list(descriptions)}")
    return _load(_tables(()), name)


PLUGIN_GROUP = "apb_catalog.sets"
"""The entry-point group through which installed packages add sets."""


def plugin_folders(points: EntryPoints) -> dict[str, Traversable]:
    """The set folder each entry point names, by set name.

    Raises:
        ValueError: Two entry points name one set.
    """
    repeated = sorted(
        name for name, count in Counter(point.name for point in points).items() if count > 1
    )
    if repeated:
        raise ValueError(f"several installed plugins name the sets {repeated}")
    return {point.name: resources.files(point.value) for point in points}


@cache
def _plugin_folders() -> dict[str, Traversable]:
    """Every installed plugin's set folder, by set name."""
    return plugin_folders(entry_points(group=PLUGIN_GROUP))


def _plugins() -> _Plugins:
    """The plugin folders as a cache key, by set name."""
    return tuple(_plugin_folders().items())


def set_descriptions() -> dict[str, SetDescription]:
    """Return every packaged and plugin set's description, by set name; the plugin sets load
    into one database with the packaged ones, so set names and prefixes stay unique.

    Raises:
        ValueError: A plugin set has a packaged set's name, or the tables break a rule.
    """
    clashing = sorted(set(packaged_descriptions()) & set(_plugin_folders()))
    if clashing:
        raise ValueError(f"plugin sets {clashing} have the names of packaged sets")
    return {_text(row, "set"): _description(row) for row in _tables(_plugins()).sets}


def load_set(name: str, /) -> LoadedSet:
    """Load one packaged or plugin set.

    Raises:
        ValueError: No packaged or plugin set has this name.
    """
    descriptions = set_descriptions()
    if name not in descriptions:
        raise ValueError(
            f"unknown set {name!r}; packaged: {list(packaged_descriptions())}, "
            f"plugins: {list(_plugin_folders())}"
        )
    return packaged_set(name) if name in packaged_descriptions() else _plugin_set(_plugins(), name)


@cache
def _plugin_set(plugins: _Plugins, name: str) -> LoadedSet:
    """Load one plugin set from the tables checked with every installed plugin's."""
    return _load(_tables(plugins), name)
