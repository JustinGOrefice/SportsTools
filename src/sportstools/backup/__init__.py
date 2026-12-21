"""Backups of the owner's own files: the bet log, the promotions and the bankroll rules.

Each backup is one archive, `sportstools-YYYYMMDD-HHMM.tar.gz`, named for the time in UTC it
was made. It is written beside that name and then renamed, so the copier that sends each new
archive off the server (deploy/compose.yaml) never sends half of one, and no archive is
written over. Archives older than the days kept are deleted, except the newest, so a file
that goes missing still has its last copy.

On the server a backup is made each night after 03:00 UTC and kept 7 days, as NoNews's own
are (#182). The store and the download cache are left out: both can be made again.
"""
