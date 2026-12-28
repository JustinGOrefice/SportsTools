# Hosting

SportsTools can run on a server for access from your own devices. The supported deployment
shares NoNews's server and Caddy reverse proxy. It is not intended as a public service: Caddy
requires a client certificate from your own certificate authority before requests reach the
app, and the app password remains a second lock.

## Files

- `Dockerfile` builds the service and web app.
- `deploy/compose.yaml` runs the service, backups and scheduled watches.
- `deploy/caddy/sportstools.caddy` configures the site for NoNews's Caddy.
- `deploy/client-certs.sh` creates the certificate authority and per-device certificates.
- `deploy/.env.example` and `deploy/offsite.env.example` describe server settings.

## Setup and operations

Follow the step-by-step [Hosting section of the README](https://github.com/JustinGOrefice/SportsTools#hosting).
It covers device certificates, server settings, backups, watches, and first installation.
Keep the CA private key and device certificates outside the repository; never commit them.

The service, proxy configuration, backups and watches are checked in CI. CI uses made-up
settings and data and does not deploy to the owner's server.
