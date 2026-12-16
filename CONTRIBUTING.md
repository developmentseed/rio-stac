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
$ uv sync --group docs
```

To manually deploy docs (note you should never need to do this because Github
Actions deploys automatically for new commits.):

```bash
$ uv run mkdocs gh-deploy -f docs/mkdocs.yml
```
