# Contributing

Issues and pull requests are more than welcome.

**dev install**

```bash
$ git clone https://github.com/developmentseed/rio-stac.git
$ cd rio-stac
$ uv sync
```

You can then run the tests with the following command:

```sh
uv run pytest --cov rio_stac --cov-report term-missing
```

**pre-commit**

This repo is set to use `pre-commit` to run *isort*, *flake8*, *pydocstring*, *black* ("uncompromising Python code formatter") and mypy when committing new code.

```bash
$ uv run pre-commit install
```

**Docs**

```bash
$ git clone https://github.com/developmentseed/rio-stac.git
$ cd rio-stac
$ uv sync --group doc --python 3.11
```

Create API docs

```bash
$ uv run --with "numpy<2" pdocs as_markdown --output_dir docs/docs/api/ --exclude_source --overwrite rio_stac.stac
```

Hot-reloading docs:

```bash
$ uv run mkdocs serve -f docs/mkdocs.yml
```

To manually deploy docs (note you should never need to do this because Github
Actions deploys automatically for new commits.):

```bash
$ uv run mkdocs gh-deploy -f docs/mkdocs.yml
```
