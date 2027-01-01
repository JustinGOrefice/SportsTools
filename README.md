# SportsTools

SportsTools is a personal fantasy football and sports betting assistant for your own accounts. It reads your Sleeper leagues, helps you evaluate lineups, waivers and player values, compares promotion and market prices you enter, and keeps a private log of your own bets. It never logs in to a sportsbook or places bets.

This is a personal project. It is not affiliated with Sleeper, FanDuel, DraftKings, BetMGM, Fanatics, the NFL, nflverse, CollegeFootballData or CollegeBasketballData, and nothing in it is betting advice. Sports betting is for people aged 21 and over. If gambling is a problem for you or someone you know, call 1-800-GAMBLER.

## Quick start

Install [uv](https://docs.astral.sh/uv/), then:

```bash
uv sync
cp .env.example .env   # set SLEEPER_USERNAME
uv run sportstools leagues
uv run sportstools start-sit
```

See [Getting Started](https://github.com/JustinGOrefice/SportsTools/wiki/Getting-Started) for setup details and [Using the CLI](https://github.com/JustinGOrefice/SportsTools/wiki/Using-the-CLI) for command options.

## Documentation

- [Using the CLI](https://github.com/JustinGOrefice/SportsTools/wiki/Using-the-CLI): command overview and quick reference.
- [Fantasy Football](https://github.com/JustinGOrefice/SportsTools/wiki/Fantasy-Football): detailed league reports and behavior.
- [Betting](https://github.com/JustinGOrefice/SportsTools/wiki/Betting): promotions, prices, bet log and backtests.
- [Web App](https://github.com/JustinGOrefice/SportsTools/wiki/Web-App): run the browser app and install it on a phone.
- [Hosting](https://github.com/JustinGOrefice/SportsTools/wiki/Hosting): server setup and operations.
- [Data and Privacy](https://github.com/JustinGOrefice/SportsTools/wiki/Data-and-Privacy): data sources, storage and boundaries.
- [Development](https://github.com/JustinGOrefice/SportsTools/wiki/Development): project layout, checks and documentation workflow.

The plan, open issues and full provider-terms record are in [ROADMAP.md](ROADMAP.md). Wiki pages are maintained in [`wiki/`](wiki) and published when they merge to `main`.

## License

[MIT](LICENSE)
