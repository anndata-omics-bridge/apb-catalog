# APB Catalog — agent rules

The closest `AGENTS.md` wins. Explicit user instructions override this file.

## Testing on the Mac and on 39

Local tests on the Mac may use uncommitted changes. 39 is our CI host. Commit and push all required repositories first. Build Docker from those revisions on 39 or in remote CI, verify the digest and source revisions, then deploy that image on 39. Test only inside the deployed image. Never copy local code, builds or images to 39. Record the digest, revisions and workflow with the results.

The Custom entrapment rule stores one submission-wide observation. Map its q-values to `layers.q_value` and keep this confidence-only matrix out of the abundance set.

## Verified commands

| Task | Command |
| --- | --- |
| Synchronize | `uv sync --group dev` |
| Format | `.venv/bin/ruff format src tests scripts && .venv/bin/ruff check --fix src tests scripts` |
| Lint | `.venv/bin/ruff check src tests scripts` |
| Typecheck | `.venv/bin/pyright` |
| Dependencies | `.venv/bin/deptry .` |
| Tests | `.venv/bin/pytest --cov --cov-branch` |
| Docs tables | `make docs-tables` |
| Build | `uv build && .venv/bin/twine check dist/*` |
| Full gate | `make check` |

## Code conventions

- Fully annotate every function and method in `src/` and `tests/`, including
  private functions, callbacks, generators, fixtures, and special methods.
- Standard Pyright strict and Ruff are mandatory. Do not create baselines,
  blanket exclusions, file-wide ignores, or unqualified `# type: ignore`.
- Ruff is the sole formatter and linter. Do not add Black, isort, Flake8, mypy,
  or another overlapping formatter/type checker.
- Keep `__init__.py` empty and import from defining modules inside this package. Other anndata_bridge packages import this one only from `apb_catalog.api`, or `apb_catalog.api_pandas` for the pandas API on AnnData objects, and it imports them only from theirs.
- Use Google-style docstrings for public APIs and the configured 100-character
  line length.

## Lookup behaviour

- The catalog is scverse AnnData plus a mapping layer, nothing new: a name is tried as a catalog key, then as the level's own field, and otherwise answers exactly as AnnData does. `get` returns `None` where `adata.var.get` and `adata.layers.get` do; `[...]` raises `KeyError` where AnnData raises it. The one addition: a `var` or `obs` field APB2 left out for holding one value (recorded in the level's `uns` result) answers that value on every row
- Add no errors, defaults or guards of the catalog's own for a name it cannot map; the API user handles `None`
- Before calling a lookup behaviour a problem, check what AnnData does; only a deviation from AnnData is one. The full contract is in [docs/api.md](docs/api.md)

## What the catalog holds

- A row exists because a downstream application reads it (apb-export, apb-aggregate, apb-proteobench, …). A new apb2 level, layer or column gets no row until an application reads it
- apb2 tests what it converts; apb-catalog tests what downstream applications need. No apb-catalog test requires the catalog to cover every level, layer or column apb2 writes
- When an apb2 change fails a catalog test, first ask which application reads the field. If none does, the test is the defect, not the catalog

## Names

Words in prose (docs, the APB article) and what they are in the tables and code:

- **Catalog and set:** apb-catalog is the catalog; `abundance_alpha` and the others are its sets (`set` column, `sets.csv`; `set_name` or `*sets` as arguments, since `set` is a builtin). `Catalog` and `DataCatalog` combine the sets they are given. Never "one catalog per topic", and never "catalogue": US spelling throughout
- **Term and key:** a term is what an application asks for; its key is its name (`key` column, `keys.csv`), defined once per set with its meaning
- **Field and name:** a field is the layer or column that answers a term; its name is the `name` column of `fields.csv`, written `<layer or varm table>/<column>` with `-` for the unused part. The API tables split it into `table` (varm only) and `name`
- **Location, level and slot:** a location is `<level>/<slot>` in `fields.csv` and `key_locations.csv`; a slot is `layers`, `var`, `obs` or `varm`. The API tables split it into `level` and `slot`
- **Software and source:** software is the quantification software of an APB2 rule (`versions.csv`, `rule_coverage()`, `Catalog`'s first argument); a source is who writes a field: a software, the set's producer app such as apb-fasta, or `annotation:<convention>` (`source` column of `fields.csv` and `catalog_table()`)
- **Version:** a version is a label of `versions.csv` (`1.10`, `2.x`, `*`); a real version string such as `2.6.0` is a `software_version`; a rule's regex is its `software_version_pattern`
- **Tables:** `sets.csv`, `keys.csv`, `key_locations.csv`, `fields.csv` and `versions.csv`, described by `schema.sql`; there are no kinds and no qualifiers

## Dependency rules

### Required

- Declare every imported runtime dependency directly in `[project.dependencies]`.
- Put tests, linting, typing, building, and documentation tools in dependency
  groups; optional user-facing capabilities belong in extras.
- Update `pyproject.toml` and run `make check`; the repository commits no `uv.lock`.

### Recommended

- Prefer the standard library, then an existing direct dependency, then a small,
  maintained, typed dependency.
- Keep source independent of test, build, documentation, and CLI-only packages.

### Forbidden

- Depend on unpinned branches or undeclared transitive dependencies.
- Add parallel manifests, lockfiles, formatters, type checkers, or test runners.
- Silence a dependency or typing defect instead of fixing its source.

## Workflow

1. Preserve unrelated worktree changes.
2. Add or update focused tests with each behavioral change.
3. Run the smallest relevant check while iterating.
4. Run `make check` before handoff and report its actual result.

## Output style

Every reply must follow the output style that `outputStyle` selects in [settings.json](/Users/wolski/.claude/settings.json), currently [Answer-first](/Users/wolski/.claude/output-styles/answer-first.md). Read that file if your harness does not load it. No exceptions for long, investigative or follow-up replies.
