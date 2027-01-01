"""Which forms logged a bet, so that the same form sent again logs nothing.

Each is known by a hash, as `BetIn.form` in `api/reports.py` gives it. They are kept in the
store, since a service started again, as by an update, is a likely reason for an answer to be
lost. What is kept is little: the hash, the bet's number in the log and when it was logged.
"""

import logging
from datetime import datetime

from sportstools.store import KEPT_FORMS, LoggedForm, Store, StoreError

logger = logging.getLogger(__name__)


class LoggedForms:
    """The forms that logged a bet, kept in the store when there is one.

    This run of the service remembers those it has logged, so a store that cannot be used is
    a warning and never in the way of a bet: the forms are then known until the service stops.
    The engine asks for one and keeps one only while it holds its lock on the bet log, so this
    needs no lock of its own.
    """

    def __init__(self, store: Store | None) -> None:
        self._store = store
        self._known: dict[str, LoggedForm] = {}

    def find(self, form: str) -> LoggedForm | None:
        """What is kept of a form. None when it logged no bet, or is no longer kept."""
        kept = self._known.get(form)
        if kept is None and self._store is not None:
            try:
                kept = self._store.find_logged_form(form)
            except StoreError as error:
                logger.warning("The forms that logged a bet could not be read: %s", error)
        return kept

    def keep(self, form: str, bet_id: int, now: datetime) -> None:
        """Keep that a form logged the bet with this number."""
        kept = LoggedForm(bet_id, now)
        self._known[form] = kept
        for oldest in list(self._known)[:-KEPT_FORMS]:
            del self._known[oldest]
        if self._store is None:
            return
        try:
            self._store.save_logged_form(form, kept)
        except StoreError as error:
            logger.warning(
                "A form that logged a bet could not be kept, so it is known until the service "
                "stops: %s",
                error,
            )
