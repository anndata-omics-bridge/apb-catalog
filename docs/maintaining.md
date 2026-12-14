# Maintaining

The CSV tables under `src/apb_catalog/data/` are the source of truth, one file per table for every set; [Sets](sets.md) is generated from them.

| File | Holds |
| --- | --- |
| `schema.sql` | The one description of the tables: their columns, each column's meaning as the comment ending its line, the rules on them, and the format version as the view `format` |
| `sets.csv` | One row per set: its prefix, which asks the set alone as `c:q_value`, what its fields are, its purpose, its users, and the app that writes fields of the set, if one does |
| `keys.csv` | The root of a set: its keys, each with its PSI-MS terms, definition and an optional `evidence_url` for the consumer |
| `key_locations.csv` | Where each key may appear (`protein/layers`, or `*/obs` for every level) and how strongly consumers need it there. A key location may exist before any field maps it; loading logs a notice for it |
| `fields.csv` | One row per mapping of a key to a field: its source (the quantification software, with every column its APB2 rule writes; the set's app, such as apb-fasta; or `annotation:<convention>` for sample-annotation fields found by column prefix), the version it holds for, where it lives, the key and an optional note explaining that mapping |
| `versions.csv` | The software versions APB2 has a rule for: the label entries name, and the rule's version pattern a converted result stores; written by `make versions` from APB2's packaged rules |

A version's levels are the levels its packaged entries name; a set with vendor entries reviews every one. Nothing reads APB2's parse rules at runtime: `make versions` and the tests read them when the catalog is written.

## Updating plugin tables to format 0.37

Move each consumer reference to the matching `(set, key)` in `keys.csv`. Append `evidence_url` after `definition` and remove it from `fields.csv`. Keep `basis` as the last field column and leave it empty unless the mapping needs explanation. Vendor references belong in `evidence_urls` on the corresponding APB2 column or layer.

Resolution snapshots still use version 0.11. New entries use the mapping note or, when absent, the key definition as their required basis. Earlier snapshots retain their recorded sources.

## After an APB2 rule change

A level binds to a set's reviewed rule variant by its rule's software name, version pattern and level, so editing a rule within one version keeps its entries. Run `make versions` first; `test_versions_match_apb2s_packaged_rules` fails until then, and `test_the_entries_name_every_level_apb2_converts` until the entries name every level APB2 converts.

| Change | Do |
| --- | --- |
| A cataloged field's meaning changes | Update or remove its entries |
| A field is renamed, dropped or moved between `layers` and `var` | Fix the entries the entries test names; a move changes the id's slot, layer or table, and column |
| New rule version | Add a row with its label for each entry that still holds, in `apb_alpha` too; a `*` entry holds already; the coverage report and the apb completeness test list what is missing |
| A version pattern changes | Rewrite it in `versions.csv`; entries name the label |
| Software name changes | Rename the source field of the vendor's entry ids; the load fails until then |
| New vendor | Name APB2's columns for it in `apb_alpha`; other sets review it with no entries until they need its fields |
| A new version pattern | Give it a short label in `VERSION_LABELS` in `scripts/versions.py`; entries name that label |

Then run `make docs-tables`.

## An entry

One row in `fields.csv`:

```csv
set,source,location,name,key,basis
confidence_alpha,DIA-NN/2.x,peptidoform_ion/layers,PEP/-,pep,
```

| Column | Holds |
| --- | --- |
| `source`, `location`, `name` | Who writes the field and where it lives, built as CPE names are, two fields each: `<source>/<version>`, `<level>/<slot>`, `<layer or table>/<column>`; joined by `/` they are the entry id. `test_an_entry_id_names_where_its_field_lives` checks the grammar |
| `key` | A key `key_locations.csv` places at this location. One field with two meanings, such as a protein column APB2 marks `protein_assignment` and `fasta_accessions`, is two rows, one per key |
| `basis` | Optional explanation specific to this mapping. Keep source units, interpretation and vendor links on the APB2 parse rule |

| Id part | Holds |
| --- | --- |
| `source` | The quantification software, the app `sets.csv` names as the set's producer, or `annotation:<convention>` |
| `version` | One `versions.csv` label (`1.8–1.9`, `2.x`), or `*` for every version, later ones included; an entry holding for several, not all, versions is one row per version |
| `level`, `slot` | The quantification level, or `*` for every level in an app's or annotation convention's entry, and `obs`, `var`, `layers` or `varm` |
| `layer or table` | A layer's or `varm` table's name; `-` for obs and var |
| `column` | The APB output name of an obs, var or `varm` column, not the vendor column: `Q_Value`, not `Q.Value`; `-` for a layer; a trailing `*` matches obs columns by prefix |

The load fails when a row breaks a rule of `schema.sql` ([Checks](#checks)). A key location no field maps loads, with a notice. `test_a_key_names_one_field_per_location_and_rule_level` fails when two fields of one level and location share a key in a vendor set, but for the case it accepts, DIA-NN 1.x's protein `PG_Normalised` and `PG_MaxLFQ`; give each its own key, as `confidence_alpha` does with `library_q_value`, or accept that the lookup is ambiguous.

## Adding a set

1. Add its row, with a prefix no other set has (lowercase, not `v`), its definition, its purpose and its users, to `sets.csv`; an app that writes fields of the set goes in `producer`, `requires` and `instruction`
2. Add its keys to `keys.csv`, each with its definition and, when available, one link to the consumer documentation, and each key at every location it may appear at to `key_locations.csv`, with its requirement where consumers need it; one key per meaning an application asks for by name
3. Add its entries to `fields.csv`, each mapping a key at one of its locations
4. Catalog only the fields its consumer reads, or, for a set that qualifies an APB2 role, every field with that role
5. Add a section with its generated-block markers to `docs/sets.md`, then run `make docs-tables`

## Plugin sets

An installed package adds a set without changing this one, through the `apb_catalog.sets` entry-point group:

```toml
[project.entry-points."apb_catalog.sets"]
toy = "toy_package.toy_set"
```

The package's folder holds `sets.csv`, `keys.csv`, `key_locations.csv` and `fields.csv` with the set's rows only, in the columns `schema.sql` declares; a set being planned may hold its `sets.csv` row alone. Its rows load into one database with the packaged ones, so the same rules check them, and set names and prefixes stay unique across packages.

`DataCatalog`, `sets()`, `rule_coverage()` and `apb-catalog check` then work as for a packaged set. A name a packaged set or another plugin already uses, or a row of another set in the plugin's folder, raises `ValueError`.

An app that runs after conversion, such as apb-fasta, is the set's `producer` in `sets.csv`, with `requires`, the metadata path recording its run joined by `.`, and `instruction`; its entries name it as their source and version `*`. Until the result records that run, a set of the app's entries alone, such as `fasta_peptides_alpha`, raises `ValueError` with the instruction when `DataCatalog` opens; in a set with vendor entries too, and in `Catalog`, the app's entries answer `unknown` with the instruction. A set has one producer at most; an app whose commands record separate runs, as apb-fasta's `verify-peptides` and `merge-annotations` do, gets one set per command.

## Checks

The loader runs `schema.sql` in an in-memory SQLite database and loads the packaged and plugin CSV files into it. Every problem is reported at once, with its CSV line where it has one and the rule's name:

| Check | Fails when |
| --- | --- |
| The header | A CSV file's columns differ from its table's in `schema.sql` |
| `NOT NULL`, `PRIMARY KEY`, `UNIQUE` | A required cell is empty, or a set, prefix, key, key location, field or version repeats |
| `prefix_pattern`, `prefix_not_v` | A set's prefix is not lowercase letters, digits and `_`, or is `v` |
| `producer_complete` | A set's `producer`, `requires` and `instruction` are not all filled or all empty |
| `location_pattern`, `requirement_level` | A location is not `<level>/<slot>` with a slot `obs`, `var`, `layers` or `varm`; a requirement is not `required`, `recommended` or `optional` |
| `source_pattern`, `name_pattern`, `name_by_slot`, `nothing_open` | A source is not `<software>/<version>`; a name is not `<layer>/-` for a layer, `<table>/<column>` for `varm`, `-/<column>` otherwise; a source, version, level, layer or column is left open |
| `annotation_scope`, `prefix_names_annotation_only` | An annotation field names a version or a slot other than `obs`; a field other than an annotation's ends in `*` |
| Foreign keys | A key names no set, a key location no key, a field no key location |
| `check_key_has_location` | A key has no location |
| `check_vendor_version` | A vendor field names a software or version `versions.csv` does not list |
| `check_field_scope` | An app field names a version, or a vendor field the level `*` |
| `check_producer_has_fields` | A set's producer writes none of its fields |
| `notice_unmapped_key_locations` | Logged, not raised: a key location no field maps yet |

`tests/test_schema.py` breaks the packaged tables on purpose, once per rule, and checks the rule catches it.

| Test | Fails when |
| --- | --- |
| `test_versions_match_apb2s_packaged_rules` | `versions.csv` differs from APB2's packaged rules; run `make versions` |
| `test_entries_name_fields_the_rules_retain` | An entry names a field the rule of one of its version patterns does not keep |
| `test_packaged_sets_load` | The packaged tables break a rule of `schema.sql` |
| `test_every_packaged_set_states_its_purpose_and_users` | `fields.csv` and `sets.csv` disagree |
| `test_domain_sets_hold_no_apb2_columns` | A set other than `apb_alpha` names an APB2 `ProForma_*` column |
| `test_vendor_flags_answer_only_where_the_rule_reads_the_vendor` | A vendor entry names `apb_Decoy` or `apb_Contaminant` on a rule that reads no vendor input for it |
| `test_apb_entries_name_fixed_columns_or_role_columns` | An `apb_alpha` entry names neither a fixed column nor the column its rule marks with the role its key names |
| `test_every_set_answers_without_apb2s_rule_declarations` | A lookup, the coverage check or the long table reads APB2's parse rules |
| `test_a_key_names_one_field_per_location_and_rule_level` | Two fields of one software version, level and location share a key in a vendor set, beyond the accepted DIA-NN 1.x case |
| `test_a_key_location_exists_before_any_field_maps_it` | A key location no field maps fails to load, logs no notice, or loses its requirement |
| `test_the_sets_page_matches_the_generator` | `docs/sets.md` differs from `make docs-tables` |
| `tests/test_bundle.py` | The bundle cannot be built, for example a new version pattern has no `SAMPLE_VERSIONS` entry in `scripts/build_bundle.py` |

| Command | Runs |
| --- | --- |
| `.venv/bin/pytest tests/test_schema.py tests/test_source.py tests/test_catalog.py tests/test_coverage.py tests/test_docs.py` | The catalog checks but the bundle's, while editing |
| `make docs-tables` | Regenerates the tables of `docs/sets.md` |
| `make schema` | Regenerates the snapshot JSON Schema after a snapshot model change |
| `make versions` | Rewrites `versions.csv` from APB2's packaged rules |
| `make bundle` | Builds the language bundle (catalog tables) and its test bundle (expected answers, synthetic results) into `build/`; a release attaches both, and `make update-bundle` in apbCatalogR ships them there |
| `make check` | Format, lint, types, dependencies, tests, build and documentation |
| `make check-full` | All of `make check`, then resolve a DIA-NN q-value with the installed wheel outside the checkout |
| `apb-catalog check SET_NAME` | Every packaged rule level against one set's requirements |
