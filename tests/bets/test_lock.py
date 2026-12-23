import errno
import sys
import threading
import time
from pathlib import Path

import pytest

from sportstools.bets import lock
from sportstools.bets.commands import LINK, correct_bet, name_player, settle_bet
from sportstools.bets.lock import changes_log, lock_path, log_lock
from sportstools.bets.log import BetLogError, read_log, write_log
from sportstools.config import Settings
from tests.bets.builders import NOW, bet
from tests.bets.holder import Holder, held_elsewhere

BUSY = (
    r"the bet log is being changed elsewhere, and was still busy after 0\.3 seconds\. "
    r"Nothing was changed: try again\."
)


@pytest.fixture
def log(tmp_path: Path) -> Path:
    path = tmp_path / "data" / "bets.csv"
    write_log(path, [bet()])
    return path


def test_the_lock_is_a_file_beside_the_log(tmp_path: Path) -> None:
    assert lock_path(tmp_path / "data" / "bets.csv") == tmp_path / "data" / "bets.csv.lock"


def test_a_change_waits_for_one_elsewhere_then_says_the_log_is_busy(
    log: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lock, "LOCK_WAIT", 0.3)

    with held_elsewhere(log):
        started = time.monotonic()
        with pytest.raises(BetLogError, match=BUSY), log_lock(log):
            pass
        waited = time.monotonic() - started

    assert waited >= 0.3
    with log_lock(log):
        pass


def test_a_change_goes_ahead_once_the_other_lets_go(log: Path) -> None:
    holder = Holder(log)
    holder.take()
    letting_go = threading.Timer(0.5, holder.let_go)
    letting_go.start()
    started = time.monotonic()

    with log_lock(log):
        waited = time.monotonic() - started

    letting_go.join()
    assert waited >= 0.4


def test_a_change_to_the_log_waits_its_turn_too(log: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lock, "LOCK_WAIT", 0.3)

    with held_elsewhere(log), pytest.raises(BetLogError, match=BUSY):
        settle_bet(log, 1, "won", NOW)

    (unchanged,) = read_log(log)
    assert unchanged.is_open


def test_correcting_a_bet_and_naming_its_player_wait_their_turn_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "bets.csv"
    settings = Settings(None, tmp_path / "cache", bankroll_file=tmp_path / "bankroll.toml")
    prop = bet(market="player_pass_yds", selection="Over", point=250.5, player="Quinn Backer")
    write_log(log, [prop])
    monkeypatch.setattr(lock, "LOCK_WAIT", 0.3)

    with held_elsewhere(log):
        with pytest.raises(BetLogError, match=BUSY):
            correct_bet(log, 1, {"stake": 25}, settings, NOW, fields=LINK)
        with pytest.raises(BetLogError, match=BUSY):
            name_player(log, 1, "Other Backer", NOW, fields=LINK)

    assert read_log(log) == [prop]


def test_a_change_inside_another_holds_the_log_once(
    log: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lock, "LOCK_WAIT", 0.3)
    inside = []

    with log_lock(log), log_lock(log):
        inside.append(True)

    assert inside == [True]
    # Let go of at the end, so another process can take it.
    with held_elsewhere(log):
        pass


def test_threads_take_turns(log: Path) -> None:
    order: list[str] = []
    holding = threading.Event()

    def first() -> None:
        with log_lock(log):
            holding.set()
            time.sleep(0.3)
            order.append("first")

    thread = threading.Thread(target=first)
    thread.start()
    holding.wait(10)
    with log_lock(log):
        order.append("second")
    thread.join()

    assert order == ["first", "second"]


def test_a_thread_waiting_its_turn_says_the_log_is_busy_too(
    log: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lock, "LOCK_WAIT", 0.3)
    holding = threading.Event()
    done = threading.Event()

    def other() -> None:
        with log_lock(log):
            holding.set()
            done.wait(10)

    thread = threading.Thread(target=other)
    thread.start()
    holding.wait(10)
    try:
        with pytest.raises(BetLogError, match=BUSY), log_lock(log):
            pass
    finally:
        done.set()
        thread.join()


def test_one_wait_covers_the_turn_in_this_process_and_the_file(
    log: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lock, "LOCK_WAIT", 0.6)
    waiting = threading.Event()
    refused: list[str] = []

    def other() -> None:
        # Takes its turn here at once, then waits for the file another process holds.
        waiting.set()
        try:
            with log_lock(log):
                pass
        except BetLogError as error:
            refused.append(str(error))

    with held_elsewhere(log):
        thread = threading.Thread(target=other)
        thread.start()
        waiting.wait(10)
        time.sleep(0.1)
        started = time.monotonic()
        with pytest.raises(BetLogError, match=r"still busy after 0\.6 seconds"), log_lock(log):
            pass
        waited = time.monotonic() - started
        thread.join()

    assert len(refused) == 1
    # About 0.5 seconds for the thread's turn, then what is left of 0.6 for the file: not
    # 0.6 more.
    assert 0.55 <= waited < 0.9


def test_a_change_gets_what_it_was_given_and_gives_back_its_answer(log: Path) -> None:
    @changes_log
    def change(path: Path, first: int, *, second: str) -> tuple[Path, int, str]:
        """Changes nothing."""
        return path, first, second

    answer = change(log, 1, second="two")

    assert answer == (log, 1, "two")
    assert change.__name__ == "change"
    assert change.__doc__ == "Changes nothing."


def test_a_lock_file_that_cannot_be_opened_is_an_error(log: Path) -> None:
    lock_path(log).mkdir()

    cannot_open = r"could not open .*bets\.csv\.lock to change the bet log"
    with pytest.raises(BetLogError, match=cannot_open), log_lock(log):
        pass


def test_a_lock_that_fails_for_another_reason_is_an_error(
    log: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_args: object) -> None:
        raise OSError(errno.EBADF, "Bad file descriptor")

    if sys.platform == "win32":
        monkeypatch.setattr(lock.msvcrt, "locking", fail)
    else:
        monkeypatch.setattr(lock.fcntl, "flock", fail)

    with pytest.raises(BetLogError, match=r"could not lock .*: Bad file descriptor"), log_lock(log):
        pass
