# Development

## Checks

```bash
uv run pre-commit install     # once per clone: hooks run on commit and push
uv run pre-commit run --all-files

uv run ruff check --fix && uv run ruff format
uv run mypy
uv run pytest                 # fails below 80% coverage
uv run pytest -m integration --no-cov   # the tests that call Sleeper, nflverse and The Odds API

npm --prefix web ci           # once, and after web/package-lock.json changes
npm --prefix web run lint     # oxlint, with typescript-eslint's strict type-checked rules
npm --prefix web run typecheck
npm --prefix web test         # vitest
npm --prefix web run build    # type check, then write web/dist
```

Tests run against synthetic data in Sleeper's, nflverse's and The Odds API's formats. Real
league data and provider responses are never committed. The web app's tests run against a
made-up league too, and never reach the service. The integration tests are skipped
unless asked for. The ones for The Odds API are also skipped without `ODDS_API_KEY`, and
one of them costs one credit. CI runs nflverse's alone, each Tuesday
([nflverse.yml](https://github.com/JustinGOrefice/SportsTools/blob/main/.github/workflows/nflverse.yml)).
A failure there blocks no merge and shows in the Actions tab. Run the ones for Sleeper and
The Odds API by hand. GitHub turns a public repository's weekly runs off after 60 days with
no activity in it, and the Actions tab turns them on again.

Every check runs again in CI, which also audits the locked dependencies of both the Python
package and the web app, and reviews the dependencies a pull request adds. CI runs on Linux,
and runs the type check and the Python tests on Windows too, under Git Bash, so the code
that takes another way there, such as the bet log's lock, is checked on each pull request.
On Windows, run pytest from Git Bash as well: it has the bash and openssl that the tests of
`scripts/phone-cert.sh` need, and without them those tests are skipped. CodeQL scans
each pull request, and a ruleset blocks the merge while it reports a warning or a security
alert of medium or higher. `main` is protected: changes go through a pull request, the
checks must pass, and pull requests are squash-merged. Dependabot opens weekly pull
requests, and each one waits for the owner, since Claude's review skips them. A minor or
patch update merges itself once the owner has approved it and CI passes. The owner reviews
and merges majors by hand, and every update to actions and container images. Dependabot
leaves the `Dockerfile`'s Python and Node alone: raise them by hand, with the versions the
rest of the project uses.

Claude reviews each pull request ([claude-review.yml](https://github.com/JustinGOrefice/SportsTools/blob/main/.github/workflows/claude-review.yml)).
It comments inline on each problem it finds, or approves the pull request if it finds
none. Merging needs that approval and every review thread resolved. Each push starts a
new review, and the approval has to come after the last push. GitHub keeps an earlier
approval when a push leaves the pull request's diff as it was, such as merging `main`
into the branch, so the ruleset asks for the last push to be approved as well. Claude
skips drafts, Dependabot's pull requests and any pull request that changes the workflow
file, because the action runs only the copy on `main`.

The reviewer may only read: the repository's files, the pull request's title, text and diff,
and the official documentation of what the project uses. It writes nothing but comments on that
pull request and its approval.
[`scripts/review_commands.py`](https://github.com/JustinGOrefice/SportsTools/blob/main/scripts/review_commands.py)
checks each command it runs and has the list of sites. The same forms and sites stand in the
workflow, so change them together; a test compares them.

The tools behind the checks are pinned too. GitHub Actions and the hooks in
`.pre-commit-config.yaml` are pinned to commits, with the version in a comment. CI takes
uv's version from the `Dockerfile` and pip-audit's from `uv.lock`, where it has a group of
its own, `audit`, that `uv sync` leaves out. Dependabot raises all of these. gitleaks is
raised by hand: its commit in `.pre-commit-config.yaml`, and its version and checksum in
`ci.yml`. CI runs the hooks' file checks as well, so a commit made without the hooks is
held to them.

Auto-merge is turned on only when each package in Dependabot's pull request is known to be
a minor or patch update. It gives the commit a short message of its own, in place of the
packages' release notes. A merge by hand on GitHub's page starts from the release notes, so
clear them there, or merge with a message:

```bash
gh pr merge 123 --squash --body "Raised by Dependabot. The release notes are in the pull request."
```

## Layout

```
src/sportstools/   the package
  sleeper/          the Sleeper client, its models, the lineup view, and the `refresh`
                    command, which fetches the player list at a set time each day
  projections/      past results from nflverse, the baseline, the usage model and the spread
  lineup/           the lineup optimizer, the confidence in each call, the report, the
                    alerts on the lineup as it is set, the chance to win the matchup, the
                    chance to make the playoffs and the chance to win the title
  waivers/          the free-agent pool, the ranked targets with drops and bids
  values/           each player's worth above a replacement player in a league, the age
                    curves a dynasty league's later seasons use, and the rookie picks each
                    team of one holds and what they are worth
  trades/           a trade's worth to both teams in it, from each team's lineups, and
                    its report
  draft/            a draft as it is held: the order of its picks, whose turn it is, and
                    the players still there, by a forecast until the season begins and by
                    the league's values after that, with its report
  exposure/         what rides on each game across the leagues and the open bets
  review/           past weeks' lineups against the best there were and the tool's own,
                    the draft's picks against the going rate, the trades and the waiver
                    moves, the `review` command, and the layout and HTML pages that the
                    web app and `review --html` share
  odds/             odds maths, the client for The Odds API, the consensus fair chance,
                    the NFL's team names, the matching of players' names and the
                    Pennsylvania markets list
  promos/           promotion types, their valuation, the best-play search, the report and the
                    bets it recommends as the bet log takes them
  smart_bets/       the prices that beat the fair price, their stakes and the list
  bets/             the bet log, closing-line value, bankroll rules and the year-end summary
  backtest/         past weeks replayed to grade the projections, the confidence figures and one
                    projection source against another
  api/              the FastAPI service behind the web app, its login, and the `serve` and
                    `password` commands
  backup/           the `backup` command: dated archives of the bet log and its history,
                    the promotions and the bankroll rules, and the nightly loop
  push/             web push (its encryption and signing), the lineup alerts sent before
                    each round of kickoffs, the weekly digest sent before each week's first
                    game, the notification that a backup or a watch needs a look, and the
                    `alerts --watch`, `digest` and `push-key` commands
  weekly.py         which week or season it is, and one week's lineup, waiver, value, trade,
                    alert, matchup, playoff and exposure work, shared by the CLI and the
                    service
  betting.py        the promotions and smart bets work, shared the same way
  store.py          the SQLite file that keeps backtest runs, login sessions, the devices
                    with notifications on, the digests and lineup alerts sent, which
                    devices' push services refuse them, when the last device was dropped as
                    its push service said that they had ended there or as nothing could be
                    sent to it, which backups and watches were reported as needing a look,
                    and which forms logged a bet, for the web app and the watches
  outline.py        a report's indented lines as an outline, for the web app and the HTML
                    pages
  places.py         where each league tool's notes send you next, on the command line or
                    in the web app
  cli.py            the command line
  services.py       what the nightly backup and each watch keep of their last look, and the
                    line on each that the Settings page and that notification show
  clock.py          the time now, for the command line, the service and its login
  config.py         the settings, read from the environment and `.env`
web/                the web app: React and TypeScript, built by Vite
deploy/             the hosted copy's compose file, its Caddy site and the client
                    certificate script (Hosting); `Dockerfile` builds its image
tests/              pytest tests
scripts/            `serve.sh`, which builds and runs the web app, `phone-cert.sh`, which
                    makes the certificate a phone needs to install it, `github-setup.sh`,
                    which applies the repository's settings and rulesets, and the Python
                    scripts that measured figures cited in ROADMAP
                    (`backtest_stash.py`, `same_game_*.py`, `prop_*.py`,
                    `narrow_win_prop.py`, `early_win.py`, `college_same_game.py`,
                    `nba_same_game.py`, `rookie_picks.py`, `draft_forecast.py`,
                    `check_reseeding.py`, `kicker_pull.py`, `kicker_spread.py`,
                    `alternate_pushes.py`, `night_leader.py`,
                    `quarterback_later.py`)
.github/            CI workflows, Dependabot, issue and PR templates, rulesets
```
## Wiki and project rules

Edit documentation in the repository's `wiki/` folder and include it with the change it describes. The `Publish the wiki` workflow syncs merged pages to GitHub and stops if the live wiki has an untracked change.

Read [AGENTS.md](https://github.com/JustinGOrefice/SportsTools/blob/main/AGENTS.md) and [ROADMAP.md](https://github.com/JustinGOrefice/SportsTools/blob/main/ROADMAP.md) for contribution, source-terms and legal rules.
