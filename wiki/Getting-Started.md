# Getting Started

SportsTools needs [uv](https://docs.astral.sh/uv/) and Python 3.15. The commands below use
synthetic examples only; your local data stays outside the repository.

## Install

```bash
git clone https://github.com/JustinGOrefice/SportsTools.git
cd SportsTools
uv sync
```

Make a local settings file and set your Sleeper username:

```bash
cp .env.example .env
```

Then try the read-only league and lineup commands:

```bash
uv run sportstools leagues
uv run sportstools lineup
uv run sportstools start-sit
```

SportsTools reads Sleeper's documented API without a login. It does not change lineups or
submit waiver claims. See [Data and Privacy](Data-and-Privacy) before configuring other
services.

## Explore more

Use `uv run sportstools --help` for the complete command list. Start with
[Using the CLI](Using-the-CLI) for report descriptions. To use the browser app, see
[Web App](Web-App); for a server, see [Hosting](Hosting).

The full setup and command reference, including environment variables, is in the
[README quick start](https://github.com/JustinGOrefice/SportsTools#quick-start).
