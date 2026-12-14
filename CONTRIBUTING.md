# Contributing to APB Catalog

## Ask for help or report a bug

Use [APB Catalog issues](https://github.com/anndata-omics-bridge/apb-catalog/issues) for usage questions, bug reports and requests for new terms. To ask about a lookup, include the set and key, software and version, quantification level and the field you expected.

For a bug, add your Python, apb-catalog and apb2 versions, a minimal command or Python call, and its output. For a mapping correction, link the vendor documentation or a public example that establishes the column's meaning and units. Omit confidential files and sample identifiers.

Everyone participating follows the [code of conduct](CODE_OF_CONDUCT.md). Use the private reporting address there for conduct concerns.

## Set up and test

Use Git, Make, [uv](https://docs.astral.sh/uv/) and Python 3.13 or later. Fork [apb-catalog](https://github.com/anndata-omics-bridge/apb-catalog/fork) and replace YOUR-USERNAME below with your GitHub username. The development environment reads APB2's rules from the adjacent checkout.

```bash
git clone https://github.com/anndata-omics-bridge/apb2.git
git clone https://github.com/YOUR-USERNAME/apb-catalog.git
cd apb-catalog
git switch -c update-catalog
uv sync --python 3.13 --group dev --group docs
make test
```

## Submit a change

1. For a new key or mapping, follow [Contributing a set](docs/contributing.md) and [Maintaining the catalog](docs/maintaining.md). Check the affected set with a command such as `uv run apb-catalog check confidence_alpha`. Run `make docs-tables` after editing a set and inspect the resulting changes.
2. Include a test for any changed behaviour. Run `make check-full`. This runs `make check` for the tests, static checks, documentation and package build. It then installs the wheel in isolation and checks a DIA-NN q-value mapping outside the checkout, just as CI does on each pull request.
3. Commit your changes and run `git push -u origin HEAD`. Open a [pull request](https://github.com/anndata-omics-bridge/apb-catalog/compare) to `main` with the reason for the change, the evidence for any new mapping and the checks you ran. Link the issue if there is one.
