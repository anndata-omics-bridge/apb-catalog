# Contributing

The catalog can be extended to suit your application. New terms are supported by adding catalog entries, without changing APB2's parser, and you are welcome to create sets of your own. Together with APB2's tested parsing rules, the catalog is meant as a community resource on what quantification software reports and how applications use it.

## What a set is

A set covers one topic, such as `abundance_alpha` or `confidence_alpha`:

| Part | Holds | Example |
| --- | --- | --- |
| Keys | The root, `keys.csv`: the names an application asks by, each with its definition | `intensity`: an intensity the software never normalizes |
| Key locations | `key_locations.csv`: the levels and slots each key may appear at and, optionally, how strongly the application needs it there: `required`, `recommended` or `optional` | `intensity` at `peptidoform_ion/layers`, recommended |
| Entries | `fields.csv`: for each software version, the column that holds a key, with the tool's documentation as evidence | DIA-NN 2.x: `Precursor_Quantity` |

Two people fill a set:

- the application developer writes the keys the application needs, where, and how strongly, before any software maps them; a key location no entry maps yet loads with a notice
- the integrator writes the entries for each software version and quotes the tool's documentation

`apb-catalog check SET_NAME` then reports, for every software version APB2 converts, which required or recommended terms it lacks. The [catalog viewer](https://apps-dev.bfabric.org/proteobridge/apb-catalog/) shows every set in the browser.

## Ways to contribute

| You want | Do |
| --- | --- |
| A software version or a field a set lacks | Add its entries by pull request; see [An entry](maintaining.md#an-entry) |
| An entry corrected | Open an issue or a pull request with the evidence |
| Terms for your application, from Python, R and TypeScript | Add a set to apb-catalog by pull request; see [Adding a set](maintaining.md#adding-a-set) |
| A set released with your own application | A plugin set in your package; see below |

## A set of your own

A Python package adds a set without changing apb-catalog: the same CSV tables with only its rows, registered as an entry point:

```toml
[project.entry-points."apb_catalog.sets"]
peak_qc = "peak_qc_app.peak_qc"
```

- `DataCatalog(result, "peak_qc")`, `rule_coverage("peak_qc")` and `apb-catalog check peak_qc` work as for a packaged set
- the set stays yours: you release and version it with your application, and it can be private
- Python only: plugin sets never enter the bundle that apbCatalogR and apb-catalog-ts read; for R and TypeScript, contribute the set to apb-catalog
- [Plugin sets](maintaining.md#plugin-sets) has the details

## A mini example: two tools

A peak-shape QC app needs each ion's retention time and, if the software reports it, its peak width. The set `peak_qc` catalogs both for DIA-NN and FragPipe, in four files in the package folder `peak_qc_app/peak_qc/`. Every row of every file starts with the set's name, `peak_qc`; the tables leave that column out, and the CSV file under each table has it. apb-catalog's `schema.sql` describes every column.

`sets.csv` holds the set's one row: its prefix, what its fields are, its purpose and its users. The prefix asks this set alone, as `pqc:retention_time`; `v` is reserved, and no two sets share one. `producer`, `requires` and `instruction` stay empty: they name an app, such as apb-fasta, whose fields exist only after it has run.

| `prefix` | `definition` | `purpose` | `used_by` |
| --- | --- | --- | --- |
| `pqc` | Retention time and peak width of an ion in one run. | Peak-shape QC: where each ion eluted, and how wide its peak was. | peak-qc app |

<details markdown>
<summary>The CSV file: <code>sets.csv</code></summary>

```csv
set,prefix,definition,purpose,used_by,producer,requires,instruction
peak_qc,pqc,Retention time and peak width of an ion in one run.,"Peak-shape QC: where each ion eluted, and how wide its peak was.",peak-qc app,,,
```

</details>

`keys.csv` is where the set starts: the keys the app asks by, before any software maps them, each with what it means and its PSI-MS terms, left empty here.

| `key` | `cv_accession` | `definition` |
| --- | --- | --- |
| `retention_time` | | Where the ion eluted in this run: the apex of its elution peak. |
| `peak_fwhm` | | The width of the elution peak at half its maximum height. |

<details markdown>
<summary>The CSV file: <code>keys.csv</code></summary>

```csv
set,key,cv_accession,definition
peak_qc,retention_time,,Where the ion eluted in this run: the apex of its elution peak.
peak_qc,peak_fwhm,,The width of the elution peak at half its maximum height.
```

</details>

`key_locations.csv` places each key at one location, `<level>/<slot>`, with how strongly the app needs it there. `fields.csv` may map a key only at a location listed here.

| `key` | `location` | `requirement` |
| --- | --- | --- |
| `retention_time` | `peptidoform_ion/layers` | `required` |
| `peak_fwhm` | `peptidoform_ion/layers` | `recommended` |

<details markdown>
<summary>The CSV file: <code>key_locations.csv</code></summary>

```csv
set,key,location,requirement
peak_qc,retention_time,peptidoform_ion/layers,required
peak_qc,peak_fwhm,peptidoform_ion/layers,recommended
```

</details>

`fields.csv` maps the keys to columns: one row per column a software writes. `source`, `location` and `name` say who writes the column and where it lives, as `<source>/<version>`, `<level>/<slot>` and `<layer or table>/<column>` (see [An entry](maintaining.md#an-entry)); then come the key and the evidence. Version `*` holds for every version; DIA-NN reports `FWHM` only from 2.x, so that entry names the label `2.x`.

| `source` | `location` | `name` | `key` | `basis` | `evidence_url` |
| --- | --- | --- | --- | --- | --- |
| `DIA-NN/*` | `peptidoform_ion/layers` | `RT/-` | `retention_time` | DIA-NN README: the observed precursor retention time, in minutes. | [DIA-NN README](https://github.com/vdemichev/DiaNN#main-output-reference) |
| `DIA-NN/2.x` | `peptidoform_ion/layers` | `FWHM/-` | `peak_fwhm` | DIA-NN README: the estimated peak width at half maximum, in minutes. | [DIA-NN README](https://github.com/vdemichev/DiaNN#main-output-reference) |
| `FragPipe/*` | `peptidoform_ion/layers` | `Apex_Retention_Time/-` | `retention_time` | FragPipe outputs: the retention time of the precursor's apex intensity; the unit depends on the instrument. | [FragPipe outputs](https://fragpipe.nesvilab.org/docs/tutorial_fragpipe_outputs.html) |
| `FragPipe/*` | `peptidoform_ion/layers` | `Retention_Time_FWHM/-` | `peak_fwhm` | FragPipe outputs: the width of the precursor's elution peak at half maximum; the unit depends on the instrument. | [FragPipe outputs](https://fragpipe.nesvilab.org/docs/tutorial_fragpipe_outputs.html) |

<details markdown>
<summary>The CSV file: <code>fields.csv</code></summary>

```csv
set,source,location,name,key,basis,evidence_url
peak_qc,DIA-NN/*,peptidoform_ion/layers,RT/-,retention_time,"DIA-NN README: the observed precursor retention time, in minutes.",https://github.com/vdemichev/DiaNN#main-output-reference
peak_qc,DIA-NN/2.x,peptidoform_ion/layers,FWHM/-,peak_fwhm,"DIA-NN README: the estimated peak width at half maximum, in minutes.",https://github.com/vdemichev/DiaNN#main-output-reference
peak_qc,FragPipe/*,peptidoform_ion/layers,Apex_Retention_Time/-,retention_time,FragPipe outputs: the retention time of the precursor's apex intensity; the unit depends on the instrument.,https://fragpipe.nesvilab.org/docs/tutorial_fragpipe_outputs.html
peak_qc,FragPipe/*,peptidoform_ion/layers,Retention_Time_FWHM/-,peak_fwhm,FragPipe outputs: the width of the precursor's elution peak at half maximum; the unit depends on the instrument.,https://fragpipe.nesvilab.org/docs/tutorial_fragpipe_outputs.html
```

</details>

The app then asks by key:

<!-- not run: peak_qc is the plugin set this page builds, not installed -->
```python
from apb_catalog.api import Catalog

Catalog("DIA-NN", "2.2.0", "peak_qc").levels["peptidoform_ion"].layers.get("peak_fwhm")  # 'FWHM'
Catalog("DIA-NN", "1.9.2", "peak_qc").levels["peptidoform_ion"].layers.get("peak_fwhm")  # None
Catalog("FragPipe", "23.0", "peak_qc").levels["peptidoform_ion"].layers.get("retention_time")  # 'Apex_Retention_Time'
```

The check shows what each DIA-NN version supplies:

```console
$ apb-catalog check peak_qc dia-nn
WARN  DIA-NN 1.0–1.7 peptidoform_ion
  Field            Requirement   Column
 ───────────────────────────────────────
  retention_time   required      RT
  peak_fwhm        recommended   missing

WARN  DIA-NN 1.8–1.9 peptidoform_ion
  Field            Requirement   Column
 ───────────────────────────────────────
  retention_time   required      RT
  peak_fwhm        recommended   missing

PASS  DIA-NN 2.x peptidoform_ion
  Field            Requirement   Column
 ───────────────────────────────────────
  retention_time   required      RT
  peak_fwhm        recommended   FWHM
```

A set with entries for some tools reviews them only. `apb-catalog check peak_qc` fails every level of the tools it has no entries for, and their lookups find nothing.

## Keys

A key names one meaning, the one an app asks for by name; one column with two meanings is two entries, one per key. The catalog returns a value as the tool reports it, in the tool's unit: DIA-NN's `RT` is in minutes, FragPipe's `Apex_Retention_Time` in the instrument's unit, and the basis says so. Give a meaning its own key only when an app asks for it by name, as abundance's `intensity_ms1` names an intensity measured on MS1.

## Getting started

- See what exists in the [catalog viewer](https://apps-dev.bfabric.org/proteobridge/apb-catalog/) and on [Sets](sets.md)
- Open an [issue](https://github.com/anndata-omics-bridge/apb-catalog/issues) naming your application, the terms it needs and how strongly
- A pull request runs `make check`, whose tests compare every entry with APB2's packaged rules
