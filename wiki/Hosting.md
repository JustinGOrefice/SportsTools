# Hosting

The service can run on a server, so the app works away from home. It shares the server
NoNews runs on ([#172](https://github.com/JustinGOrefice/SportsTools/issues/172)): a Docker
container behind NoNews's Caddy, at a subdomain of nonews.dev.

**Only your own devices can reach it.** Caddy asks each device for a client certificate
signed by a certificate authority (CA) of your own, and refuses a device without one in the
TLS handshake, before any request reaches the service. The service's password stays as a
second lock behind it. Nobody else gets as far as the login page.

| File | What it is |
|------|------------|
| `Dockerfile` | The service with the built web app, run as `sportstools serve --host 0.0.0.0 --behind-proxy` by a user of its own |
| `deploy/compose.yaml` | The `sportstools` service and its `data` volume, on the `sportstools-proxy` network that NoNews's compose file makes, with no port published; and `backup` and `backup-offsite`, which back the files up each night and copy the backups off the server; `close-watch`, which reads closing prices near each kickoff; `alerts-watch`, which sends the lineup alerts before each round of kickoffs; `digest-watch`, which sends the weekly digest before each week's first game; and `refresh-watch`, which fetches Sleeper's player list each day at 11:40 AM Eastern. A small volume of its own, `offsite-status`, holds when a copy off the server last went through |
| `deploy/.env.example` | The server settings for Sleeper, The Odds API, the web app password hash and notification signing key |
| `deploy/offsite.env.example` | The off-server bucket's settings, which only `backup-offsite` reads |
| `deploy/caddy/sportstools.caddy` | The site, which NoNews's Caddy imports from that folder |
| `deploy/client-certs.sh` | Makes the CA, and a certificate for each device |

`--behind-proxy` is for a service that only a proxy serving https can reach. The service
listens without https of its own, takes the device's address and scheme from what the
proxy forwards, and asks for the password on any `--host`, `127.0.0.1` included. The data
volume holds the bet log and its history, the promotions, the bankroll rules, their backups,
the store of logins, backtest runs, devices with notifications on, digests and lineup alerts
sent, and forms that logged a bet, what each backup and watch last did, and the download cache.
The image sets their paths, and the server's `deploy/.env` holds only your Sleeper username, your
Odds API key, the password's hash and the key for notifications with its contact address, and
`deploy/offsite.env` only the bucket's settings.

The image, the compose file and the site are checked in CI: the image runs behind Caddy,
a request without a certificate, or with one from another CA, is refused, as is one larger
than the service or Caddy takes, and a backup reaches a stand-in for the bucket. A request that
gives another site's name in the handshake and this one's after it is refused too. Caddy refuses
those by itself where a site asks for client certificates, as long as NoNews's Caddyfile does not
set `strict_sni_host insecure_off`.

## First setup

1. **Make the certificates on your computer, never on the server.** In Git Bash:

   ```bash
   sh deploy/client-certs.sh ca ~/sportstools-ca               # once: asks for a passphrase
   sh deploy/client-certs.sh device ~/sportstools-ca phone     # one for each device
   sh deploy/client-certs.sh device ~/sportstools-ca laptop
   ```

   Keep `~/sportstools-ca` outside the repository and in your own backups. Its `ca.key`
   signs the certificates, so whoever has it and its passphrase can let a device in. Each
   device's `.p12` has a password of its own, which the device asks for as it installs it.
2. **Point the subdomain at the server**, with an `A` record (and `AAAA` for IPv6), "DNS
   only" at Cloudflare as NoNews's are. The name appears in the public certificate logs once
   Caddy gets its certificate, so anyone can see it exists, but not reach it.
3. **Get the code and settings on the server**, beside NoNews:

   ```bash
   git clone https://github.com/JustinGOrefice/SportsTools.git && cd SportsTools/deploy
   cp .env.example .env && chmod 600 .env
   nano .env   # SLEEPER_USERNAME, ODDS_API_KEY, SPORTSTOOLS_PASSWORD_HASH,
               # SPORTSTOOLS_PUSH_KEY, SPORTSTOOLS_PUSH_CONTACT
   ```

   For the hash, run `uv run sportstools password` on your computer and copy the
   `SPORTSTOOLS_PASSWORD_HASH=` line it writes to `.env` there. For the key for
   notifications, copy the line `uv run sportstools push-key --print` prints there, and
   set the contact to a `mailto:` address of yours. Then copy the CA's
   certificate, and only that, from your computer:
   `scp ~/sportstools-ca/client-ca.pem <server>:SportsTools/deploy/caddy/`.

   Backups go to the bucket NoNews's own go to, under `sportstools/`, so the copier takes
   NoNews's settings for it, which only it reads:

   ```bash
   (umask 077; grep '^OFFSITE_' ~/NoNews/deploy/.env > offsite.env)
   ```

   NoNews's lifecycle rule deletes the copies there after 30 days if it covers the whole
   bucket. If it covers only NoNews's folder, add one for `sportstools/` in the provider's
   console.
4. **Turn the site on in NoNews's `deploy/.env`**, as NoNews's wiki (Hosting) says:

   ```bash
   SPORTSTOOLS_HOSTNAME=<the subdomain>
   SPORTSTOOLS_CADDY_DIR=/home/<you>/SportsTools/deploy/caddy
   ```

   Then, in NoNews's `deploy/`, check Caddy's configuration before Caddy restarts with it,
   so a mistake cannot take NoNews's sites down, and start it:

   ```bash
   docker compose run --rm --no-deps caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
   docker compose up -d
   ```
5. **Start SportsTools**, in `SportsTools/deploy`: `docker compose up -d --build`. After a
   minute `docker compose ps` shows the service healthy, and `backup`, `backup-offsite`,
   `close-watch`, `alerts-watch`, `digest-watch` and `refresh-watch` running.
6. **Move your files onto the server**, from your computer, so that there is one bet log:

   ```bash
   for file in bets.csv bets.history.csv promos.toml bankroll.toml; do
     [ -f "$file" ] || continue   # the history is there once it keeps a bet's row
     ssh <server> "cd SportsTools/deploy && docker compose exec -T sportstools sh -c 'cat > /data/$file'" < "$file"
   done
   ```

   Then rename the copies on your computer, such as to `bets.csv.moved`, so that no
   command there writes to them by mistake.
7. **Install each device's certificate**, then delete the `.p12` wherever you sent it:
   - **iPhone:** AirDrop or email the `.p12` to it and open it, then under Settings,
     Profile Downloaded, Install. Safari uses it, and so should the app added to the home
     screen, though that has not been tried yet.
   - **Android:** under Settings, search for "certificate" and choose Install a
     certificate, then VPN and app user certificate, and pick the `.p12`. CA certificate
     refuses it: the phone needs no CA, since the site's own certificate is a public one.
   - **Windows:** open the `.p12`, choose Current User, and let Windows place it.

   The browser asks which certificate to use the first time: pick the one this device's
   `.p12` installed. The choice is remembered, so after a wrong one, or none, the site
   answers `ERR_BAD_SSL_CLIENT_AUTH_CERT` without asking again until the browser is closed
   for good (on Android, Force stop under its app info). Then open the subdomain, log
   in, and install the app as under [Installing it](Web-App#installing-it). Turn the notifications
   on under Settings, from the installed app on an iPhone.

## Day to day

- **The bet log is on the server now**, so the `bets` commands run there:
  `docker compose exec sportstools sportstools bets list`. The web app's Bets page does
  most of what they do. `bets remove` asks before it removes a bet, and reads the answer
  typed through `exec -T` or `ssh` too. Only `y` or `yes` then Enter removes it: Ctrl+D,
  like any other answer, removes nothing. Without a terminal there (`exec -T`, or `ssh`
  without `-t`), Ctrl+D alone also warns that the input ended with no answer, since it
  cannot be told from no input at all, and Ctrl+D after a `y` takes a second Ctrl+D to
  leave the bet, since the first only passes the `y` on, and an Enter typed instead
  removes it. Give it `--yes` where there is no input to answer from, as with `ssh -n`,
  `< /dev/null` or nohup; without it, nothing is removed there, with a warning. `exec -T`
  reads the input in the command's place and passes on only its end, so one it cannot
  read, as under nohup, warns too rather than being an error.
- **Updates,** in `SportsTools/deploy`:

  ```bash
  git pull && docker compose pull --ignore-buildable && docker compose build --pull && docker compose up -d
  ```

  The pull brings rclone, which copies the backups off the server, at the release that
  `deploy/compose.yaml` names. The build starts from the newest images of the Python and Node
  versions in the `Dockerfile`, security fixes included. A newer rclone or uv comes as a pull
  request from Dependabot, and reaches the server with the update after you merge it. Only the
  last command starts anything again, and it runs only once the ones before it went through, so
  a download or a build that fails leaves everything running as it was. A change to `deploy/caddy/` also needs
  `docker compose restart caddy` in NoNews's `deploy/`.
- **Old images:** an update leaves the image it replaced on the disk. To clear those built
  for SportsTools, once the new one runs:
  `docker image prune --filter label=com.docker.compose.project=sportstools`. It leaves
  NoNews's images and any with a tag, such as one you tagged to go back to. Don't add `-a`,
  which takes the tagged ones too.
- **When the app says the service is not answering:** Caddy answered and the service did
  not, as for a moment while an update starts it again. If it lasts longer than a minute or
  two, `docker compose ps` and `docker compose logs sportstools` in `SportsTools/deploy`
  show why.
- **When the app says the service cannot be reached:** nothing answered at all. Check the
  device's connection, wait a minute in case the server is starting again, then check the
  device's certificate. An app used before opens from the copy it keeps, also when its
  certificate is refused. A private tab has no copy, so the site opened there shows the
  browser's own error.
- **When the app says that a form may have gone through:** its answer was lost, and one of the
  two messages above follows. Look for what you sent before you send it again, as
  [Web App](Web-App#installing-it) explains. A bet that was logged twice is taken out with
  **Remove bet**.
- **A new device:** `client-certs.sh device ~/sportstools-ca <name>`, then install it.
- **A lost device:** make a new CA in a new folder, copy its `client-ca.pem` over the old
  one on the server, run `docker compose restart caddy` in NoNews's `deploy/`, and give each
  device you keep a new certificate. Change the password too.
- **Certificates run out:** a device's after 825 days and the CA's after ten years. Make
  new ones before then; `openssl x509 -enddate -noout -in ~/sportstools-ca/phone.pem` says
  when.
- **Whether it all still runs:** the Settings page says when the last backup was made, when
  it was last copied off the server and when each watch last looked, and marks one that
  needs a look. `alerts-watch` notifies your devices of it too.
  [When a backup or a watch needs a look](#when-a-backup-or-a-watch-needs-a-look) has what
  to do then.
- **Closing prices:** `close-watch` runs `bets close --watch --props` on the server, so
  each open bet's closing price is read near its kickoff, player props and alternate lines
  included, at the credits that Bet log describes. A game is read up to twice more before its
  kickoff when your book shows no price that can be kept. `docker compose logs close-watch` shows
  each read. It names your bets, and only root on the server can read it.
- **Lineup alerts:** `alerts-watch` runs `alerts --watch` on the server and sends the alerts
  to each device that turned notifications on. `docker compose logs alerts-watch` shows each
  check. It names your leagues and players, and only root on the server can read it. The
  store in the volume keeps which alerts and rounds reached a device, which devices were
  sent each week's alerts with no game, and what a device whose push service could not take
  a notification is owed, so an update, which starts it again, does not send again an alert
  with no game, or a round, that reached one before, a device turned on in the middle of a
  week gets them at the next check, not at every update, and a device owed a notification
  gets it once. On a server set up before it came, add the key and the contact to
  `deploy/.env` as step 3 says, then update.
- **Weekly digest:** `digest-watch` runs `digest --watch` on the server and sends each
  week's digest 3 hours before its first kickoff, with the key and to the devices the lineup
  alerts use. `docker compose logs digest-watch` shows each as it was sent, which is shorter
  than the digest a tap on it opens in the app. It names your leagues, and only root on the
  server can read it. The store in the volume keeps which weeks' digests were sent, and each
  device a digest is owed to, so an update, which starts it again, never sends one twice, and
  sends a device owed it the digest alone. It is held to 768 MB, twice the most it was
  measured to use, as it builds the projections.
- **Player list:** `refresh-watch` runs `refresh --watch` on the server and fetches
  Sleeper's player list each day at 11:40 AM Eastern, before the lineup alerts' check for
  the 1 PM games, as [The player list](Fantasy-Football#the-player-list-before-the-1-pm-games) says. The
  other containers read it from the cache in the volume, and leave the fetch to it, so the
  alerts and the digest go out with it. `docker compose logs refresh-watch` shows each
  fetch, and names no league or player. It needs no settings, so on a server set up before
  it came, update. It is held to 256 MB, over twice the most it was measured to use, as it
  never reads the list into players.
- **Backups**, as NoNews's are: each night after 03:00 UTC, `backup` puts the bet log and
  its history, the promotions and the bankroll rules in one archive in the volume's
  `backups/`, and keeps 7 days of them. Every hour `backup-offsite` copies each new one to
  the bucket under `sportstools/`, where it is never written over and the lifecycle rule
  deletes it after 30 days. `docker compose logs backup backup-offsite` shows each. To make
  one now: `docker compose exec backup sportstools backup --to /data/backups`.
- **Restoring a backup:** list them, set the current file aside, and unpack the one you
  want over it, with the service and `close-watch` stopped, away from a kickoff with an
  open bet, as Changing a file by hand (below) explains. Name `promos.toml` or
  `bankroll.toml` in place of `bets.csv` to restore that file instead. Keep the bet log's
  history, `bets.history.csv`, as it is: it only gains rows, so an older copy would lose
  the bets removed since the backup, and the earlier rows of those changed, and the removed
  bets' numbers could be given again. A bet removed since then is back in the restored log,
  to remove again, and one changed since then is back as it was, to change again.
  Restore the history only when it cannot be read, after setting it aside too, and leave out
  the names to restore every file only when they are all lost:

  ```bash
  docker compose stop sportstools close-watch
  docker compose exec backup ls /data/backups
  docker compose exec backup cp /data/bets.csv /data/bets.csv.before-restore
  docker compose exec backup tar -xzf /data/backups/sportstools-YYYYMMDD-HHMM.tar.gz -C /data bets.csv
  docker compose start sportstools close-watch
  ```

  For a copy from the bucket, download it in the provider's console, send it in, and unpack
  it the same way from `/tmp/restore.tar.gz`:
  `ssh <server> "cd SportsTools/deploy && docker compose exec -T backup sh -c 'cat > /tmp/restore.tar.gz'" < sportstools-YYYYMMDD-HHMM.tar.gz`.
- **Changing a file by hand:** the bankroll rules have no form in the app, so this is how
  they change. It also fixes what no form or `bets` command can, such as a row in the log
  that cannot be read. A bet logged twice is taken out with **Remove bet** or `bets remove`
  instead, which keep its row in the history, where deleting the row by hand would lose it
  and let its number be given again. A wrong stake, or another detail typed wrong, is
  corrected with **Correct bet** or `bets edit`, and a wrong result is changed with **Change
  result** or `bets settle --reason`, which keep the earlier row there too. The image has no
  editor, so the file is copied out, edited on the server, checked and swapped in whole. In
  `SportsTools/deploy`, with the stop, the check and the start for your file:

  ```bash
  file=bets.csv   # or promos.toml, or bankroll.toml
  docker compose stop sportstools close-watch   # promos.toml: sportstools; bankroll.toml: none
  docker compose exec backup sportstools backup --to /data/backups
  (umask 077; docker compose exec -T backup cat /data/$file > ~/$file)
  nano ~/$file
  docker compose exec -T backup sh -c "cat > /data/$file.new" < ~/$file
  docker compose exec backup sportstools bets list --file /data/$file.new       # bets.csv
  docker compose exec backup sportstools promos --list --file /data/$file.new   # promos.toml
  docker compose exec backup sportstools bets bankroll --rules /data/$file.new  # bankroll.toml
  docker compose exec backup mv /data/$file.new /data/$file
  docker compose start sportstools close-watch  # the ones stopped
  rm ~/$file
  ```

  What writes the file is stopped first: the service writes the bet log and the
  promotions, `close-watch` the bet log, and nothing the bankroll rules. Their changes take
  turns through a lock that a change from outside does not take, so a change of theirs
  between the copy out and the `mv` would be lost. The app is away until the service starts
  again. `close-watch` reads each game's closing price shortly before its kickoff, so an
  open bet whose game kicks off while the watch is stopped never gets one: change the bet
  log away from such a kickoff, which the Bets page's **Closing prices** names as the next.
  The file's commands run in `backup`, which has the service's image, volume and user.
  `cat` leaves the new file the service's own, where `docker compose cp` would leave it
  root's, and `mv` swaps it in at once, so nothing reads it half written. The check says
  what it cannot read in the copy; edit it again and send it in again until it reads, and
  only then `mv`. `promos --list` also takes a promotion whose time has passed out of the
  copy, as the app does when you read the promotions' prices, add a promotion or remove
  one. The backup made at the start is the undo, as under Restoring a backup. The copy in
  `~` holds your real bets or promotions, so it is deleted at the end.
- **Memory:** the service's container is held to 768 MB, twice the most it was measured
  to use, and each other container has its own limit, with the reason beside it in
  `deploy/compose.yaml`.
- **What a container may do:** it can write only to its volumes, so a file that a command in
  one is to keep goes under `/data`. It has none of the rights Docker leaves root in a
  container, and can gain none. Two are given something back. `backup` has a `/tmp` of 16 MB, kept
  in memory until it stops, for a backup brought from the bucket. `backup-offsite` has root's
  right to read another user's files, as the backups are. Only the web service is given all of
  `.env`. Each watch is given the settings it reads, by name in `deploy/compose.yaml`, and so
  never the password's hash.

## When a backup or a watch needs a look

Under **Backups and watches**, the Settings page has a line on each of the six services that
run beside the web app: the last backup first, then the last copy off the server, then each
watch. A line is marked, with an edge and in bold, when that service needs a look. It then
says what is wrong and which log shows why:

| Service | Marked when |
|---------|-------------|
| `backup`, `close-watch`, `alerts-watch`, `digest-watch`, `refresh-watch` | It has not looked for 30 minutes past the time it should have, so it has stopped |
| The same | It runs, but none of its looks has gone well for 2 hours, as when Sleeper or The Odds API does not answer. Time in which it did not run, as while the server was off, does not count |
| `backup` | The newest archive in the volume is over 28 hours old. It makes one in each UTC day, after 03:00, so one you make by hand just after midnight UTC is followed by one up to about 27 hours later. With an `--hour` later than 3, it has as many hours more |
| `backup` | An archive too old to keep could not be deleted for 2 hours. Each night's backup is made all the same, and the delete is tried again every 10 minutes |
| `backup-offsite` | The last copy that went through was over 3 hours ago, or none has gone through for 3 hours. It copies every hour. With no bucket in `offsite.env` the line says that it is not set up, and is not marked. Once copies have gone through, the last one's time stays and is marked instead, since the file may have been lost |
| `alerts-watch`, `digest-watch` | It runs, but the push service of every device with notifications on refuses what it is sent, so nothing reaches you |
| The same two | It runs, but no device has notifications on, as the last one was dropped once its push service said that they had ended there, or since the address or a key kept for it could not be used |

A lineup check or a digest that failed counts as a problem until one goes well or the week
has none left to make. A price that `close-watch` lost to a short outage does until The Odds
API answers again. It counts until a price is read, however far off the next game is, when
the month's credits are used up, the key is refused, the bet log could not keep the price,
or a second outage in a row lost one. A check or a read that the watch died in counts as one
that failed, a read of prices until the next goes well. Once you know why, starting the
watch again takes the mark out. A file that says what a service last did and cannot be read
is marked too, and the line says so.

A season that is over, a week with no games and a push service that is busy or cannot be
reached are not problems of a watch's.

**When every push service refuses the notifications,** as once the key in `.env` was
replaced, both `alerts-watch` and `digest-watch` are marked, and say since when nothing
reaches any device. One refuses by answering HTTP 400, 401, 403 or 413
([Lineup alerts](Fantasy-Football#on-your-phone-before-each-round-of-kickoffs)), whether to
an alert, a digest or a test. While one device still gets them neither is marked, and only
the logs say that another was refused. To get them again:

1. On each device, open the Settings page. Under **Notifications**, press **Turn off** and
   then **Turn on notifications on this device**. Once the key was replaced, the page shows
   them as off, with only the second to press, which also has the service forget the address
   the device had with the old key.
2. Press **Send a test**. It says whether the notification went through, and why not.
3. Open the page again: the mark is gone once one device is on anew, or gets a notification.
   Until then the line stays as it was, and starting a watch again does not take the mark out.

If the test is refused on a device that was just turned on, look at `SPORTSTOOLS_PUSH_KEY`
and `SPORTSTOOLS_PUSH_CONTACT` in `.env`: Apple's push service, for one, may refuse
notifications without a contact. `docker compose logs alerts-watch digest-watch` has what the
push services answered the watches.

**When the last device was dropped,** both are marked too, and say when. A push service
answers HTTP 404 or 410 once a device's notifications have ended there, and the service then
sends that device nothing more. It does the same with a device whose address or a key, as the
store holds it, cannot be used, as in a damaged store, and both lines then give that as the
reason. The part on notifications says when as well. A device dropped while another still has
them on marks nothing, nor does turning them off in the app. To get them again:

1. On each device, open the Settings page. Under **Notifications**, press **Turn on
   notifications on this device**. The page shows them as off on a device that was dropped,
   and turning them on gives it a new address at its push service.
2. Press **Send a test**. It says whether the notification went through, and why not.
3. Open the page again: the mark is gone once one device is on.

A push service does not say why a device's notifications ended. So a phone on which you
blocked them, in the browser's settings or the phone's own, is marked as well, since that ends
them too. If you meant that, turn them on and then off again in the app, on any device: turning
them off there says that you know, and the mark goes.

**What to do about any other mark,** in `SportsTools/deploy`, with the service that the line
names:

```bash
docker compose ps -a                          # is it there, and is it up?
docker compose logs --tail 50 alerts-watch    # what it said last
docker compose up -d                          # start whatever is not running
docker compose restart alerts-watch           # or start one again that is stuck
```

Starting one again sends nothing twice. If the log of `backup-offsite` says that the copy
failed, or that no bucket is set, the bucket's settings in `offsite.env` or the bucket itself
are the first to check, then `docker compose up -d` again. A log that only starts over, with
no check finished, is of a watch that dies in it, as when it takes more memory than its limit
in `deploy/compose.yaml`. When the backup and every watch seem to have stopped at once but
are up, the disk is probably full, so that none can keep what it last did: `df -h` shows it.

Such a mark goes at the service's next look that goes well, or, for the backup and the copy,
with the next one made. After an update, or once the server has been off, every line can be
marked for a moment, until each has looked again.

**A notification** goes to each device with notifications on, so you need not open the page:

- `alerts-watch` sends it, for every service but itself. `digest-watch` sends the one on
  `alerts-watch`, and takes over the others while `alerts-watch` has stopped.
- It goes once a service has been found marked at two looks at least 30 minutes apart, so an
  update sends none, and once for each time a service stops, however long it lasts. Several
  found together go in one. Nothing is sent when a service is well again.
- While the disk is full, one notification names every service that seems to have stopped by
  then, and no other goes until there is room again.
- It goes between 9 AM and 9 PM Eastern. One found at night waits for the morning, and is
  dropped if the service is well by then.
- It says what the page says, and a tap opens the page. It names no league, player or bet.
- It needs the key in `.env`, as the lineup alerts do. Without one it is only in the log.
- None goes to say that every push service refuses them, or that the last device was dropped,
  since it would reach no device either. The page alone says that.

**No notification does not prove that all is well.** When both `alerts-watch` and
`digest-watch` have stopped, or the whole server, Docker or its network has, nothing is left
to send one. None arrives either when no device has notifications on, or while every push
service refuses them. The Settings page shows each of these but the server's, and an app that
does not open is a sign of that one.

Each service keeps what it last did in the data volume, in
`/data/store/services/<service>.json`, which holds times and flags and nothing else, and the
copier in its own small volume. So one you stop for good, or take out of the compose file, is
marked until its file is gone, and so are copies you end by taking the bucket out of
`offsite.env`. Once it has stopped, take the file out:

```bash
docker compose exec backup rm /data/store/services/refresh-watch.json   # a watch's
docker compose run --rm --no-deps --entrypoint rm backup-offsite /status/last-copy   # the copier's
```

A server set up before this came needs only the update.

## The service

The service is a [FastAPI](https://fastapi.tiangolo.com/) app in `src/sportstools/api/`,
and `uv run sportstools serve` runs it without building anything. Its answers are JSON
under `/api`, described at `/api/openapi.json`:

| Path | What it answers |
|------|-----------------|
| `/api/health` | That the service is up, and its version |
| `/api/settings` | The settings page, with until when this device is logged in, whether a device can turn notifications on, and what each backup and watch last did, with those that need a look `flagged` |
| `/api/notice` | The notice under every page, which answers without a session |
| `/api/overview` | The Leagues page |
| `/api/alerts` | What needs fixing in each league's lineup |
| `/api/digest` | This week's digest, whole, which its notification says in fewer words, or why there is none |
| `/api/leagues/{league_id}/lineup` | One league's recommended lineup |
| `/api/leagues/{league_id}/matchup` | The chance to win one league's matchup |
| `/api/leagues/{league_id}/waivers` | One league's waiver targets |
| `/api/leagues/{league_id}/playoffs` | The chance to make one league's playoffs and to win its title |
| `/api/leagues/{league_id}/trade` | One league's other teams with their players and rookie picks, and what a trade (`?give=` and `?get=`, by Sleeper id or by a pick's `pick_id`, once for each) does for both teams |
| `/api/leagues/{league_id}/values` | Each player's value in one league (`?top=` for how many of the most valuable, 20 if left out), and your rookie picks' in a dynasty league |
| `/api/exposure` | What rides on each game, across leagues and open bets |
| `/api/draft` | Each league's drafts that are not over, read from Sleeper each time (`?top=` for how many of the players still there, 15 if left out), with `again`, the seconds after which to read them again, `null` once none is left to follow |
| `/api/review` | The lineups you set in one league of a season (`?league=`, the first if left out), against the best and the tool's own |
| `/api/review/draft` | The picks your teams made in a season's drafts |
| `/api/review/trades` | What each side of your teams' trades got afterwards |
| `/api/review/waivers` | What the players your teams picked up and dropped did next, and what each league's waiver claims went for |
| `/api/promos` | The promotions, from the prices last read |
| `/api/promos/same-game` | What a price is worth for a listed same-game parlay (`?promotion=`, `number=`, `price=`, `pair=` and `games=`, the last once for each game), from the prices last read |
| `/api/smart-bets` | One sport's smart bets, from the prices last read for it (`?sport=`, by The Odds API's key such as `basketball_nba`, the NFL if left out), with the sports to choose from |
| `/api/check-price` | The form that checks a price typed in: its sports, the markets and boxes of each, and the most a check can cost. It reads no prices |
| `/api/bets` | The bet log's report and every bet, each with its `version`, its details and, once settled, its result |
| `/api/bets/bankroll` | The bankroll rules and where they stand |
| `/api/bets/summary` | The year's record; `?year=2025` for another year |
| `/api/backtest` | The last backtest run, and whether one is running |

The Leagues page, the alerts, the exposure and a league's lineup, matchup, waivers, trade
and values take `?week=15` for a later week, and answer 404 for a week that is over, with
a `review` link to that week's review; the playoffs and the digest always look from the week
it is now. Once the regular season is over, all of them answer 404 with a link to the season's
review, but for a dynasty league's trade, values and waivers, with no `week` and no `weeks`
to pick. Its trade and values count the seasons to come. Until the league is renewed, its
waivers say only that moves open again in the next season's league, and then they give what
[`waivers`](Fantasy-Football#waivers) gives in the renewed league. A dynasty league renewed before the
regular season is over gets those of the renewed league from then on, with no `week` and no
`weeks`, at the address of either league. The Leagues page's answer lists those
leagues under `kept`, until each has a week 1 of the next season. The reviews take
`?season=2025` for another season, and the lineups' `?week=8` for one finished week alone.
Each of them takes `?refresh=true` to skip the cache.

Twenty-two more paths answer only a `POST` from the app itself. All but one,
`/api/push/devices/check`, do something:
`/api/promos/prices` and `/api/smart-bets/prices` read prices, the second for the sport in
its `?sport=`, `/api/promos/same-game/log`
logs a same-game parlay at the odds and the stake it was placed at, when those odds are
worth taking (with the `pair` and the `games` `/api/promos` gave it, answering 409 if the parlay
with its number is now another or is in the log already), `/api/promos/log` logs a bet the
promotions recommend at the odds and the stake it was placed at (`{"promotion": "Sunday
bonus", "version": "...", "odds": 180, "stake": 25}`, all required, with the `version`
`/api/promos` gave the bet, answering 409 if it is no longer recommended or is in the log
already), `/api/smart-bets/log` logs a bet the
smart bets list in the same way, with the bet's `sport` in place of the promotion
(`{"sport": "basketball_nba", "version": "...", "odds": 104, "stake": 7.5}`, with the
`version` `/api/smart-bets` gave it), `/api/check-price` says what a price typed in is worth, with
the fields of `bets check` as JSON and its line and odds as text (`{"book": "fanatics", "game":
"chiefs", "market": "spreads", "point": "-6.5", "odds": "+104"}`), and can read prices for it,
`/api/check-price/log` logs that bet at the odds and the stake it was placed at (`{"bet": {...},
"odds": 104, "stake": 3.5}`, with the `bet` the check gave, answering 409 if it is in the log
already or its game is no longer listed), `/api/promos` adds a promotion, with its
settings named as in `promos.toml`, `/api/promos/remove` takes one out by its name
(`{"name": "Sunday bonus"}`), and both take the promotions that are over out of the file,
as `/api/promos/prices` does, `/api/bets` logs a bet placed, with the fields of `bets add`
as JSON and, if you like, a `form_id` of 16 to 64 letters, digits and hyphens, which keeps the
same request sent again from logging the bet twice, `/api/bets/{bet_id}/link` matches a bet to
its game with those of `bets link`
(`{"game": "chiefs"}`), `/api/bets/{bet_id}/leg` matches a parlay's next leg with those of
`bets leg`, `/api/bets/{bet_id}/player` names a prop's player (`{"player": "First
Last"}`), `/api/bets/{bet_id}/settle` settles a bet or changes a settled one's result
(`{"version": "...", "result": "won"}`, both required, with the `version` `/api/bets` gave
it, `payout` for a cash-out and, to change a result, a `reason`, answering 409 if the bet
has changed since or a change's reason is blank), `/api/bets/{bet_id}/edit` corrects a
bet's details, with those of `bets edit` that change (`{"version": "...", "stake": 25}`, a
detail given as `null` taken out, and a `reason` for a settled bet, answering 409 as
settling does), `/api/bets/{bet_id}/remove` takes a bet
out of the log into its history (`{"version": "...", "reason": "logged twice"}`, with the
`version` `/api/bets` gave it and a reason, both required, answering 409 if the bet has
changed since or the reason is blank), `/api/bets/close` reads the closing
prices due, as `bets close` does (`{"props": true}` reads the props and alternate lines
too), `/api/backtest/run` runs the backtest, `/api/push/devices` keeps a device's
subscription so the lineup alerts and the weekly digest go to it (`{"endpoint": "...", "keys": {"p256dh": "...", "auth": "..."}}`, as the browser gives
it), `/api/push/devices/remove` stops sending to one (`{"endpoint": "..."}`),
`/api/push/devices/check` says whether the service has one (`{"on": true}`), given its
endpoint the same way, so that no log has the address, and
`/api/push/test` sends it a test. Each needs the header `X-SportsTools: 1`, which another website cannot send
through your browser. A value a path cannot use answers 422, saying which and why. A request
whose body is over 256 KB answers 413, before more of it than that is kept, and Caddy
refuses one over 300 KB itself, with the same status and no words. The service holds at most
100 connections open, Caddy's to it included, and for one more closes the one that has waited
longest for its request or, when most are being answered, for its answer. On a
network, two more do: `/api/login` takes the password as JSON (`{"password": "..."}`) and
sets the session's cookie, and `/api/logout` ends the session.
There every other path answers 401 without a session, `/api/login` answers 401 for a wrong
password and 429, with a `Retry-After` header, during the wait after too many.

The front end is React and TypeScript in `web/`, built by Vite. To work on it, run the
service and Vite's dev server side by side. The dev server reloads on each change and
passes `/api` to the service:

```bash
uv run sportstools serve      # the service, on port 8000
npm --prefix web run dev       # the pages, at the address it prints
```
