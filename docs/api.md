# Python API

Everything is imported from `apb_catalog.api`, except the pandas `DataCatalog`, which `apb_catalog.api_pandas` holds ([pandas](#pandas)). [Get started](getting-started.md) shows each call on real results.

## Catalogs

| Constructor | Answers from |
| --- | --- |
| `DataCatalog(result, *sets, enforce=None)` | An apb2 `ParsedLevels` result: the rule each level was converted with; the named sets alone, so `apb_alpha`, the fields `apb2 convert` writes, answers only when named |
| `Catalog(software, software_version, set_name, enforce=None)` | The packaged APB2 rule whose version pattern admits `software_version`, such as `"2.6.0"`; no data |

| Member | `DataCatalog` | `Catalog` |
| --- | --- | --- |
| `levels[name]` | one result level with AnnData's slots, looked up by key; see [Levels](#levels) | one rule level with the same slots, holding names |
| `fields()` | Polars `DataFrame`: the [long table](#the-long-table)'s columns plus `present`, `constant` | same |
| `snapshot(set_name=None)` | `ResolutionSnapshot` of one set's lookups so far; the first set named by default; `ValueError` when no set is named | — |
| `resolve(request)` | `Resolution` of one explicit request, recorded for the snapshot: status `resolved`, `missing`, `ambiguous` or `unknown`, with candidates and reasons; an undecided answer is a status, not an `UnresolvedField` | — |
| `description` | the first set named: its `purpose` and `used_by` | same |
| `DataCatalog.answering_sets(result)` | the sets `DataCatalog(result, name)` opens, a `list[str]`: every packaged and plugin set but one whose app has not run on the result or whose annotation it does not record; a static method, so nothing raises | — |

- A key is one of the set's keys, listed per set with its definition in [Sets](sets.md), such as `intensity_norm_settings`: an intensity carrying whatever cross-run normalization the run's settings chose
- `resolve` takes a request naming a level, optionally a location and a key; `apb_catalog.api` exports neither its type, `FieldRequest`, nor `Resolution`
- A level's `var` also reads feature-aligned `varm` tables, such as apb-fasta's `fasta_validation`, which `fasta_peptides_alpha` catalogs
- A `var` or `obs` field APB2 left out because every row held one value answers that value on every row, as if the column were there: through its key, its own name and `name()`. `fields()` lists it `present` with that value as `constant`; a left-out layer stays absent, `present` false with its `constant`
- A level answers only for its own entity: `peptidoform_ion` for precursors, `protein` for protein groups
- Composed sets: a key routes to the sets that define it; two sets naming different fields for one key on one level raise `ValueError` when the catalog is built; a slot's `keys()` and `fields()` cover every set; `enforce` checks each set's requirements when the catalog opens
- With no set named, every name is the level's own, as in AnnData

## Levels

`DataCatalog(result, "abundance_alpha", "confidence_alpha").levels["protein"]` has AnnData's slots and returns what AnnData returns, with polars in place of pandas; the pandas `DataCatalog` returns AnnData's own values, and `Catalog`'s levels hold names:

| Slot | `DataCatalog` | pandas `DataCatalog` | `Catalog` |
| --- | --- | --- | --- |
| `X` | numpy matrix, runs × features: the level's primary layer | AnnData's `X` | — |
| `layers[key]` | numpy matrix, runs × features | the matrix AnnData holds | `str`, the layer's name |
| `var[key]`, `obs[key]` | polars `Series`; `var` also reads `varm` tables | pandas `Series` | `str` |
| `var[[key, …]]`, `obs[[key, …]]` | polars `DataFrame` of every column the keys name, in order; a `varm` column is named `table/column` | pandas `DataFrame` | `tuple[str, ...]` |
| `get(key)` on a slot | the value, or `None` where `[key]` raises `KeyError` or only a field of an app that has not run would answer | same | `str` or `None` |
| `name(key)` on a slot | `str`: the name of the field `get` reads, such as `'PEP'`; a `varm` field `table/column`; `KeyError` when there is none | same | same |
| `obs_names`, `var_names` | polars `Series` of strings: the key columns, joined by `\|` | AnnData's own index | — |
| `keys()` on a slot | `set[str]`: the keys the level offers there | same | same |

- Lookup follows cf_xarray: a key first, then the level's own name in that slot, else `KeyError`; `UnresolvedField` when the key names several fields or one the catalog cannot decide
- Past the mapping, a slot answers as scverse AnnData's does: `get` returns `None` where `adata.var.get` and `adata.layers.get` do, and `[...]` raises `KeyError` where AnnData raises it. The catalog adds no error or default of its own, so a key of a set not named, such as `chromatography_alpha`'s `aligned_peak_end` in a catalog of `confidence_alpha`, is `None` from `get`; the caller handles it
- A prefix makes the lookup exact, since a vendor may name a column as a key is named: a set's prefix asks that set alone, so `c:q_value` is the confidence set's q-value or nothing, never Sage's own `q_value` column; `v:` asks the level's own name alone, so `v:q_value` is that column, never the catalog. `sets()` lists each set's `prefix`; `v` is reserved
- A list reads every field a key names, as cf_xarray's `ds.cf[["name"]]`: both contaminant flags where the vendor and apb-fasta each set one, every prolfquapp `group` column; it still raises `UnresolvedField` for a field the catalog cannot decide
- `keys()` and `in` know keys only; vendor names are read, not listed
- Every key `keys()` lists reads: an app's keys, such as apb-fasta's `fasta_matches_contaminant`, are there once the app has run. `DataCatalog(result, "fasta_peptides_alpha")` on a result apb-fasta has not verified raises `ValueError` when it opens, naming what to run; `DataCatalog.answering_sets(result)` says beforehand which sets open
- A key may name the primary layer and then answers `X`; `layers` holds the other layers, as in AnnData
- A matrix is built once per level and shared by every later answer

### Prefixes

A prefix before the key asks one set alone; `v:` asks the level's own names alone. Every slot, `[...]`, `get`, `name` and a list take it.

| Prefix | Asks |
| --- | --- |
| `a:` | `abundance_alpha` |
| `c:` | `confidence_alpha` |
| `pb:` | `proteobench` |
| `apt:` | `alphapepttools` |
| `rt:` | `chromatography_alpha` |
| `apb:` | `apb_alpha` |
| `annot:` | `obs_annotation_alpha` |
| `fpep:` | `fasta_peptides_alpha` |
| `fprot:` | `fasta_proteins_alpha` |
| `v:` | the level's own field of that name, never the catalog |

On a synthetic DIA-NN 1.8.1 result, four runs by six precursors:

```python
from pathlib import Path

from apb2.api import read_parsed_levels
from apb_catalog.api import Catalog, DataCatalog

diann = read_parsed_levels(Path("diann.h5mu"))
ion = DataCatalog(
    diann,
    "abundance_alpha",
    "confidence_alpha",
    "proteobench",
    "chromatography_alpha",
    "apb_alpha",
).levels["peptidoform_ion"]

ion.layers["c:q_value"].shape          # (4, 6)
ion.layers.name("c:q_value")           # 'Q_Value'
ion.layers.name("pb:q_value")          # 'Q_Value'
ion.layers.name("a:intensity")         # 'Precursor_Quantity'
ion.layers.name("rt:retention_time")   # 'RT'
ion.var.name("c:library_q_value")      # 'Lib_Q_Value'
ion.var.name("apb:peptidoform_ion")    # 'ProForma_ion'
```

`confidence_alpha` and `proteobench` both have the key `q_value`; `c:` and `pb:` say which set answers. `v:` reads the vendor's field and never a key, so a vendor column named as a key, such as Sage's `q_value`, stays reachable:

```python
ion.layers.name("q_value")             # 'Q_Value'
ion.layers.name("v:Q_Value")           # 'Q_Value'
ion.layers.get("v:q_value")            # None
ion.var.get("v:Lib_Q_Value") is None   # False
```

DIA-NN has no field named `q_value`, so `v:q_value` is `None` while the key `q_value` answers. A list mixes prefixed and plain names:

```python
ion.var[["apb:peptidoform_ion", "c:library_q_value", "v:Global_Q_Value"]].columns  # ['ProForma_ion', 'Lib_Q_Value', 'Global_Q_Value']
```

A prefix of a set not named and a key its set lacks raise `ValueError`, even from `get`:

```python
confidence = DataCatalog(diann, "confidence_alpha").levels["peptidoform_ion"]
for lookup in (
    lambda: confidence.layers.get("a:intensity"),
    lambda: confidence.layers.get("c:aligned_peak_end"),
):
    try:
        lookup()
    except ValueError as error:
        print(error)
```

```text
unknown prefix 'a' in 'a:intensity'; prefixes: ['c', 'v']
unknown key 'aligned_peak_end'; keys: ['library_q_value', 'pep', 'q_value', 'quantification_q_value']
```

`Catalog` takes prefixes too; without data there are no own names, so every `v:` name raises `KeyError`:

```python
names = Catalog("DIA-NN", "2.6.0", "confidence_alpha").levels["peptidoform_ion"]
names.layers["c:q_value"]              # 'Q_Value'
```

`Catalog("DIA-NN", "2.6.0", "abundance_alpha").levels["peptidoform_ion"].layers["intensity"]` is `'Precursor_Quantity'`. Without data there is no `X`, `obs_names`, `var_names` or own name: a name that is no key the level answers raises `KeyError`, and so does every `v:` name.

## pandas

`from apb_catalog.api_pandas import DataCatalog` is the one module beside `apb_catalog.api`, for the AnnData or MuData object APB2 wrote:

- `DataCatalog(data, *sets, enforce=None)`: `data` read with `mudata.read_h5mu` or, for one level, `anndata.read_h5ad`; `ValueError` for an object without `uns["apb"]`
- The lookup is `api.DataCatalog`'s: the same keys, names, `None`, `KeyError` and `UnresolvedField`; only the values are AnnData's
- Own names are APB2's: `layers["a/b"]` reads the layer AnnData stores as `a_b`
- Levels only: `fields()`, `snapshot()`, `resolve()` and `description` stay on `api.DataCatalog`
- `DataCatalog.answering_sets(data)`: the same sets as `api.DataCatalog.answering_sets`, read from the object's APB2 record
- `as_mudata()`: a new MuData of the cataloged fields alone, each under its key, with `uns["catalog"]` recording each column; `levels[name].as_anndata()` converts one level ([A result named by catalog keys](keyed.md))

## Answers

| Answer | Means |
| --- | --- |
| a field | Exactly one cataloged field matches |
| `None` | From `get`: the level's software version was reviewed and has no such field, or the name is neither a key nor the level's own; an absent level is not in `levels` |
| `KeyError` | From `[...]` and `name` where `get` returns `None` |
| `UnresolvedField` | Two fields match equally, the set reviews no entries for the level's software version, or, from `[...]`, an app a plugin set also names has not run, in `Catalog` or in a set with vendor entries too; names the reason and candidates. `get` reads such a field as absent |
| `ValueError` | A misspelled set, a prefix of no composed set or a key its set lacks, or a version no packaged rule admits. When `DataCatalog` opens: a named set that can answer nothing on the result, such as `fasta_peptides_alpha` before `apb-fasta verify-peptides` runs, `fasta_proteins_alpha` before `apb-fasta merge-annotations` or `obs_annotation_alpha` on a result `apb2 annotate` never annotated; the message says what to run |

## Requirements and `enforce`

A set's requirement rows say how strongly a consumer needs a key on a level. `enforce` makes them binding, like a log level, and checks them once, when the catalog opens: `DataCatalog` on the levels the result has, `Catalog` on the levels of the rule its version matches.

| Opened with | `required` absent | `recommended` absent | `optional` absent |
| --- | --- | --- | --- |
| no `enforce` | opens | opens | opens |
| `enforce="required"` | raises `MissingRequiredField` | opens, one logged warning | opens |
| `enforce="recommended"` | raises | raises | opens |

- One `MissingRequiredField` lists every missing field, one line each; its `missing` holds each `(resolution, row)` pair
- Each missing field is recorded with its requirement in the set's snapshot, so the [snapshot](#snapshots)'s per-level summary counts it
- Only a field the reviewed software version lacks is missing; a field the catalog cannot decide stays an `UnresolvedField` at lookup
- A lookup does not enforce: once the catalog is open, `get` returns `None` for an absent field, as without `enforce`
- `enforce` raises `ValueError` when none of the named sets has requirement rows
- [Sets](sets.md) shows each set's requirements

## Snapshots

`attach_snapshot(parsed, snapshot)` returns a new result holding the snapshot; data is shared, not copied. `ResolutionSnapshot.model_validate(metadata["catalog"][<set>]["result"])` reads it back.

- Stored as JSON at `metadata["catalog"][<set>]["result"]`, beside other sets' snapshots
- Each level's request counts sit at that level's `metadata["catalog"][<set>]["summary"]`
- Both persist in h5ad, h5mu, Parquet and DuckDB
- Self-contained: the set's description, vocabulary (its prefix and definition), level bindings, cataloged fields, each with its key, and every answer
- The set's name is the snapshot's `set_name`
- JSON Schema: `apb_catalog/data/apb-catalog-resolution-0.11.schema.json`, regenerated by `make schema`

## The long table

`catalog_table(set_name=None)` returns the whole catalog, every set, or one set, as one row per entry and software version pattern; `apb-catalog table [SET_NAME] [--output PATH]` writes it as CSV.

| Column | Holds |
| --- | --- |
| `set` | The set |
| `source` | Who writes the field: the quantification software, an app such as `apb-fasta`, or `annotation:<convention>` |
| `version` | The version label from `versions.csv`; `*` for an app's or annotation's entry |
| `software_version_pattern` | The version pattern of the software's APB2 rule the row holds for; null for an app's or annotation's entry, which holds for every version |
| `level`, `slot`, `table` | Where the field lives: `slot` is `layers`, `var`, `obs` or `varm`; `table` only for `varm` |
| `name` | The field's name: the layer or APB column, or `prefix:<prefix>` |
| `key` | The key the field answers |
| `requirement` | `required`, `recommended` or `optional` where the set requires the field |
| `entry_id` | The entry, `<source>/<version>/<level>/<slot>/<layer or table>/<column>`; `set`, `entry_id`, `key` and `software_version_pattern` identify a row |

## Rule check

`sets()` returns one row per set: `set`, `prefix`, `purpose`, `used_by`, `has_requirements`, `entries`. `rule_coverage(set_name)` checks every packaged rule level against one set, one row per field:

| Column | Holds |
| --- | --- |
| `software`, `version`, `software_version_pattern`, `level` | The packaged rule level: a software version from `versions.csv` and a level its entries name; `version` is the label entries use |
| `slot`, `table`, `name` | Where the field lives, as in the long table; `name` is null when nothing supplies a required field |
| `key` | The key the field answers, as in the long table |
| `producer` | An app such as `apb-fasta`; null for the quantification software's fields, APB2-computed ones included |
| `requirement` | `required`, `recommended` or `optional` where the set has requirements |
| `needs` | What to run before a plugin set's field exists, such as `apb-fasta verify-peptides` |
| `verdict` | `fail` when a `required` field is missing, `warn` when a `recommended` one is, `pass` otherwise, a missing `optional` field included; null without requirements |

### Find the DIA-NN q-value

List the installed sets, inspect the mappings in `confidence_alpha`, then check which DIA-NN fields supply a q-value at the ion level.

```python
from apb_catalog.api import catalog_table, rule_coverage, sets

print(sets().select("set", "purpose"))
print(catalog_table("confidence_alpha").filter(source="DIA-NN").select("version", "name", "key"))
ions = rule_coverage("confidence_alpha").filter(
    software="DIA-NN", version="2.x", level="peptidoform_ion", key="q_value"
)
print(ions.select("slot", "name"))
```

For DIA-NN 2.x, `Q_Value` is a layer with a value per run and ion. `Global_Q_Value` is a column in `var` with one value per ion across runs.

## Command line

Inspect the same mappings for DIA-NN 2.2.0, then export the entries for all software in the confidence set as CSV.

```bash
apb-catalog meaning confidence_alpha --software DIA-NN --software-version 2.2.0
apb-catalog table confidence_alpha --output confidence.csv
```

| Command | Prints |
| --- | --- |
| `apb-catalog` | Every set with its entry count and purpose |
| `apb-catalog check SET_NAME` | `FAIL`, `WARN` or `PASS` per rule level, or `----` for every level of a set without requirements; exits 1 on a `FAIL` |
| `apb-catalog check SET_NAME SOFTWARE` | One software's rule levels, with every field and its name |
| `apb-catalog check SET_NAME [SOFTWARE] --format md [--output PAGE]` | The same as a Markdown page: one table of rule levels, or one table of fields per level |
| `apb-catalog check SET_NAME --fail-on recommended` | A level fails on a missing required or recommended field; `--fail-on optional` on any |
| `apb-catalog check SET_NAME --format tsv [--output TABLE]` | One long table for plotting: a row per rule level and field, with `present`, `supplied_by` (quant software, apb2 or the app), `counted` and the level's `verdict` |
| `apb-catalog check SET_NAME --with apb-fasta` | Fields that app writes after conversion count toward the verdict; without it they are listed but do not count |
| `apb-catalog meaning SET_NAME` | One row per rule level and field: `software`, `version`, `level`, `slot`, `table`, `name`, `key` and `producer`; `--software` with `--software-version` narrow it, `--format csv` |
| `apb-catalog table [SET_NAME]` | The long table as CSV; `--output PATH` |
