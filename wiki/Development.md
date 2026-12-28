# Development

SportsTools is a Python 3.15 project managed with `uv`. The browser app is React and
TypeScript under `web/`. Python source is under `src/sportstools/`; tests under `tests/` mirror
the package. Web tests sit beside the components they cover.

## Checks

```bash
uv sync
uv run ruff check --fix
uv run ruff format
uv run mypy
uv run pytest
npm --prefix web ci
npm --prefix web run lint
npm --prefix web run typecheck
npm --prefix web test
npm --prefix web run build
```

For a Python-only change, run the Python checks. For a change under `web/`, run the web checks
as well. Tests have an 80% coverage floor; CI also checks on Windows. Do not put real league,
bet or provider data in fixtures.

## Documentation

Edit wiki pages in `wiki/` and include them in the same pull request as the change they
describe. The `Publish the wiki` workflow syncs merged pages to the GitHub wiki and stops if
the live wiki has an untracked change. If a direct wiki edit is made, copy it back into
`wiki/` in a pull request before publishing with overwrite selected.

For contribution and legal rules, read the repository's [AGENTS.md](https://github.com/JustinGOrefice/SportsTools/blob/main/AGENTS.md)
and [ROADMAP.md](https://github.com/JustinGOrefice/SportsTools/blob/main/ROADMAP.md).
