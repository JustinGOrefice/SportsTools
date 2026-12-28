# Web App

The web app presents the reports served by SportsTools. It includes the league, lineup,
alerts, matchup, playoffs, waiver, player values, trade, draft, exposure, review, promotions,
smart bets, bet log and backtest views.

## Run locally

Install Node.js and the Python project dependencies, then run:

```bash
npm --prefix web ci
scripts/serve.sh
```

Open `http://127.0.0.1:8000`. To listen on your network, configure the password first with
`uv run sportstools password`; the service requires the password whenever it listens beyond
the loopback interface. See the [README's setup guide](https://github.com/JustinGOrefice/SportsTools#web-app)
for its network, TLS and phone-install instructions.

## Install on a phone

The hosted site can be installed as a progressive web app. On Android, open it in Chrome and
choose Install app. On iPhone, open it in Safari and choose Add to Home Screen. The site must
be served over HTTPS for installation and push notifications; follow the certificate and
hosting steps in the README.

## Notifications

Lineup alerts and the weekly digest can be sent by web push to devices that opt in. A device
can enable or disable notifications in Settings. Notifications contain the report the app
generated; they do not take actions in a league or sportsbook.
