# SportsTools's service with the web app it serves, for a server where a reverse proxy in front
# of it serves https (wiki/Hosting.md; deploy/compose.yaml).

# The web app, built here so the server needs no Node of its own.
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13.13 AS uv

FROM python:3.15-slim
COPY --from=uv /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

# Dependencies first, so a code change doesn't reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md LICENSE ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable
COPY pa-markets.toml ./
COPY --from=web /web/dist ./web/dist

# Run as an unprivileged user. /data, a volume, holds the bet log and its history, the
# promotions, the bankroll rules, their backups, the store of backtest runs, logins,
# devices with notifications on and digests sent, what each backup and watch last did, and
# the download cache.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin sportstools \
    && mkdir /data && chown sportstools:sportstools /data
USER sportstools
ENV PATH=/app/.venv/bin:$PATH \
    SPORTSTOOLS_BETS_FILE=/data/bets.csv \
    SPORTSTOOLS_PROMOS_FILE=/data/promos.toml \
    SPORTSTOOLS_BANKROLL_FILE=/data/bankroll.toml \
    SPORTSTOOLS_DATA_DIR=/data/store \
    SPORTSTOOLS_CACHE_DIR=/data/cache \
    SPORTSTOOLS_MARKETS_FILE=/app/pa-markets.toml
VOLUME /data
EXPOSE 8000

# The notice, not /api/health: the notice needs no login, so the check needs no session.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/notice', timeout=4)"]
CMD ["sportstools", "serve", "--host", "0.0.0.0", "--behind-proxy"]
