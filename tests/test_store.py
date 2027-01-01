"""The SQLite store, in a folder of the test's own."""

import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from sportstools.config import Settings
from sportstools.push.webpush import Subscription
from sportstools.store import (
    DROPPED,
    FILE_NAME,
    FORMS_KEPT_FOR,
    KEPT_FORMS,
    KEPT_RUNS,
    REFUSED,
    SCHEMA_VERSION,
    LoggedForm,
    Reach,
    Store,
    StoreError,
    open_store,
    refused_tag,
)

NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "data" / FILE_NAME)


def test_an_empty_store_has_no_backtest_and_makes_no_file(store: Store) -> None:
    assert store.latest_backtest() is None
    assert not store.path.exists()


def test_the_latest_backtest_is_the_last_one_saved(store: Store) -> None:
    store.save_backtest(NOW, "the command line", '{"run": 1}')
    store.save_backtest(NOW + timedelta(hours=1), "the app", '{"run": 2}')

    assert store.latest_backtest() == '{"run": 2}'
    # Another object over the same file reads what the first one wrote.
    assert Store(store.path).latest_backtest() == '{"run": 2}'


def test_only_the_last_runs_are_kept(store: Store) -> None:
    for number in range(KEPT_RUNS + 5):
        store.save_backtest(NOW + timedelta(minutes=number), "the app", f'{{"run": {number}}}')

    with closing(sqlite3.connect(store.path)) as connection:
        rows = connection.execute("SELECT payload FROM backtest_runs ORDER BY id").fetchall()
        version = connection.execute("PRAGMA user_version").fetchone()[0]

    assert len(rows) == KEPT_RUNS
    assert rows[0][0] == '{"run": 5}'
    assert version == SCHEMA_VERSION


def test_a_file_from_a_newer_version_is_left_alone(store: Store) -> None:
    store.save_backtest(NOW, "the app", "{}")
    with closing(sqlite3.connect(store.path)) as connection, connection:
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")

    with pytest.raises(StoreError, match="newer version"):
        store.save_backtest(NOW, "the app", "{}")


def test_a_file_that_is_not_a_database_is_an_error_that_names_no_contents(tmp_path: Path) -> None:
    path = tmp_path / FILE_NAME
    path.write_text("not a database", encoding="utf-8")

    with pytest.raises(StoreError, match="could not be used"):
        Store(path).latest_backtest()


def test_a_folder_that_cannot_be_made_is_an_error(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("a file where the folder would go", encoding="utf-8")

    with pytest.raises(StoreError):
        Store(blocker / FILE_NAME).save_backtest(NOW, "the app", "{}")


def test_settings_without_a_data_directory_have_no_store(tmp_path: Path) -> None:
    settings = Settings(sleeper_username=None, cache_dir=tmp_path / "cache")
    assert open_store(settings) is None

    kept = Settings(sleeper_username=None, cache_dir=tmp_path / "cache", data_dir=tmp_path / "data")
    store = open_store(kept)
    assert store is not None
    assert store.path == tmp_path / "data" / FILE_NAME


# Sessions of the web app's login. `api/login.py` hands the store a hash of each token and
# the salt of the password's hash, which these made-up strings stand in for.


def test_a_session_is_found_until_it_runs_out(store: Store) -> None:
    expires = NOW + timedelta(days=30)
    store.save_session("made-up-token-hash", "made-up-salt", expires, NOW)

    assert store.find_session("made-up-token-hash", "made-up-salt", NOW) == expires
    assert Store(store.path).find_session("made-up-token-hash", "made-up-salt", NOW) == expires
    assert store.find_session("made-up-token-hash", "made-up-salt", expires) is None


def test_a_session_opened_with_another_salt_is_not_found(store: Store) -> None:
    store.save_session("made-up-token-hash", "made-up-salt", NOW + timedelta(days=1), NOW)

    assert store.find_session("made-up-token-hash", "another-salt", NOW) is None
    assert store.find_session("another-token-hash", "made-up-salt", NOW) is None


def test_ended_sessions_are_not_found_and_the_others_are(store: Store) -> None:
    expires = NOW + timedelta(days=1)
    hashes = ("first-token-hash", "second-token-hash", "third-token-hash")
    for token in hashes:
        store.save_session(token, "made-up-salt", expires, NOW)

    store.end_sessions({"first-token-hash", "third-token-hash", "never-kept-hash"})

    found = [store.find_session(token, "made-up-salt", NOW) for token in hashes]
    assert found == [None, expires, None]


def test_sessions_that_ran_out_are_dropped_when_one_is_saved(store: Store) -> None:
    store.save_session("old-token-hash", "made-up-salt", NOW + timedelta(days=1), NOW)

    later = NOW + timedelta(days=2)
    store.save_session("new-token-hash", "made-up-salt", later + timedelta(days=1), later)

    with closing(sqlite3.connect(store.path)) as connection:
        rows = connection.execute("SELECT token FROM sessions").fetchall()
    assert rows == [("new-token-hash",)]


def test_looking_for_a_session_makes_no_file(store: Store) -> None:
    assert store.find_session("made-up-token-hash", "made-up-salt", NOW) is None
    store.end_sessions(["made-up-token-hash"])

    assert not store.path.exists()


def test_a_file_of_the_first_version_gains_the_later_tables_and_keeps_its_runs(
    store: Store,
) -> None:
    store.path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(store.path)) as connection, connection:
        connection.execute(
            "CREATE TABLE backtest_runs (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "generated TEXT NOT NULL, source TEXT NOT NULL, payload TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO backtest_runs (generated, source, payload) VALUES (?, ?, ?)",
            (NOW.isoformat(), "the app", '{"run": 1}'),
        )
        connection.execute("PRAGMA user_version = 1")

    store.save_session("made-up-token-hash", "made-up-salt", NOW + timedelta(days=1), NOW)

    assert store.latest_backtest() == '{"run": 1}'
    assert store.find_session("made-up-token-hash", "made-up-salt", NOW) is not None
    with closing(sqlite3.connect(store.path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == 4
    assert store.devices() == []
    assert store.sent_at("digest-2026-16") is None


# Made-up devices: the addresses and keys are shaped like a browser's, and lead nowhere.
PHONE = Subscription("https://fcm.googleapis.com/fcm/send/made-up-phone", "phone-key", "phone")
LAPTOP = Subscription("https://fcm.googleapis.com/fcm/send/made-up-laptop", "laptop-key", "laptop")


def test_an_empty_store_has_no_devices_and_makes_no_file(store: Store) -> None:
    off = store.turn_off_device(PHONE.endpoint)

    assert store.devices() == []
    assert off is False
    assert not store.path.exists()


def test_devices_are_kept_in_the_order_they_turned_notifications_on(store: Store) -> None:
    store.save_device(LAPTOP, NOW + timedelta(minutes=1))
    store.save_device(PHONE, NOW)

    assert Store(store.path).devices() == [PHONE, LAPTOP]


def test_a_device_that_turns_notifications_on_again_keeps_its_new_keys(store: Store) -> None:
    store.save_device(PHONE, NOW)
    renewed = Subscription(PHONE.endpoint, "new-key", "new-secret")

    store.save_device(renewed, NOW + timedelta(days=1))

    assert store.devices() == [renewed]


def test_a_device_taken_out_is_no_longer_sent_to(store: Store) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)

    first = store.turn_off_device(PHONE.endpoint)
    again = store.turn_off_device(PHONE.endpoint)

    assert (first, again) == (True, False)
    assert store.devices() == [LAPTOP]


# What the digest and alerts watches keep they have sent, by tag. A tag names what was sent
# and its week, and a lineup alert's its league, slot, player and problem too.


def test_an_empty_store_has_sent_nothing_and_makes_no_file(store: Store) -> None:
    assert store.sent_at("digest-2026-16") is None
    assert store.sent_tags("lineup-2026-16-") == []
    assert not store.path.exists()


def test_a_notification_kept_as_sent_is_found_by_its_tag(store: Store) -> None:
    store.save_sent("digest-2026-16", NOW)

    assert Store(store.path).sent_at("digest-2026-16") == NOW
    assert store.sent_at("digest-2026-17") is None
    # Sent again, it keeps the later time.
    store.save_sent("digest-2026-16", NOW + timedelta(hours=1))
    assert store.sent_at("digest-2026-16") == NOW + timedelta(hours=1)


def test_a_notification_taken_out_of_those_kept_is_no_longer_found(store: Store) -> None:
    # With nothing kept yet, there is nothing to take out, and no file is made for it.
    store.forget_sent("lineup-2026-15-owed-x")
    assert not store.path.exists()
    store.save_sent("lineup-2026-15-owed-x", NOW)
    store.save_sent("lineup-2026-15-owed-y", NOW)

    store.forget_sent("lineup-2026-15-owed-x")
    store.forget_sent("lineup-2026-15-owed-z")

    assert Store(store.path).sent_tags("lineup-2026-15-") == ["lineup-2026-15-owed-y"]


def test_a_tag_kept_in_place_of_others_leaves_it_alone_of_them(store: Store) -> None:
    store.save_sent("lineup-2026-15-wait-a-100", NOW)
    store.save_sent("lineup-2026-15-wait-a-200", NOW)
    store.save_sent("lineup-2026-15-wait-b-100", NOW)
    # As a pattern, `_` would match any letter.
    store.save_sent("lineup-2026-15-wait_a-100", NOW)

    later = NOW + timedelta(minutes=5)
    store.save_sent("lineup-2026-15-wait-a-50", later, replacing="lineup-2026-15-wait-a-")

    found = Store(store.path).sent_tags("lineup-2026-15-")
    assert found == [
        "lineup-2026-15-wait-a-50",
        "lineup-2026-15-wait-b-100",
        "lineup-2026-15-wait_a-100",
    ]
    assert store.sent_at("lineup-2026-15-wait-a-50") == later
    # Kept again in place of itself, it is kept once, with the time of the later write.
    store.save_sent("lineup-2026-15-wait-a-50", NOW, replacing="lineup-2026-15-wait-a-")
    assert store.sent_tags("lineup-2026-15-wait-a-") == ["lineup-2026-15-wait-a-50"]
    assert store.sent_at("lineup-2026-15-wait-a-50") == NOW


def test_the_tags_kept_for_a_week_are_found_by_how_they_begin(store: Store) -> None:
    for tag in [
        "lineup-2026-15-round-1797556500",
        "lineup-2026-15-alert-x",
        "lineup-2026-1-round-1",
        "lineup-2026-150-round-1",
        "digest-2026-15",
    ]:
        store.save_sent(tag, NOW)

    found = Store(store.path).sent_tags("lineup-2026-15-")

    assert found == ["lineup-2026-15-alert-x", "lineup-2026-15-round-1797556500"]


def test_a_prefix_is_matched_letter_for_letter(store: Store) -> None:
    store.save_sent("a_b-1", NOW)
    store.save_sent("axb-1", NOW)

    # As a pattern, `_` would match any letter, and `%` any run of them.
    underscore = store.sent_tags("a_b-")
    percent = store.sent_tags("a%")

    assert underscore == ["a_b-1"]
    assert percent == []


def test_a_file_of_version_3_keeps_its_devices_and_gains_what_was_sent(store: Store) -> None:
    store.save_device(PHONE, NOW)
    with closing(sqlite3.connect(store.path)) as connection, connection:
        connection.execute("DROP TABLE push_sent")
        connection.execute("PRAGMA user_version = 3")

    store.save_sent("digest-2026-16", NOW)

    assert store.devices() == [PHONE]
    assert store.sent_at("digest-2026-16") == NOW


FIRST = Subscription("https://fcm.googleapis.com/fcm/send/made-up-first", "a key", "a secret")
SECOND = Subscription("https://fcm.googleapis.com/fcm/send/made-up-second", "a key", "a secret")
FIRST_REFUSED = refused_tag(FIRST.endpoint)
SECOND_REFUSED = refused_tag(SECOND.endpoint)
LATER = NOW + timedelta(days=1)


@pytest.fixture
def two_devices(store: Store) -> Store:
    store.save_device(FIRST, NOW)
    store.save_device(SECOND, NOW)
    return store


def damage(store: Store, statement: str, values: tuple[object, ...]) -> None:
    """Change the store's file behind its back."""
    with closing(sqlite3.connect(store.path)) as connection, connection:
        connection.execute(statement, values)


def test_a_refusal_is_kept_from_the_first_until_one_goes_through(two_devices: Store) -> None:
    two_devices.save_refusals([FIRST.endpoint], [SECOND.endpoint], NOW)
    first = two_devices.sent_times(REFUSED)
    two_devices.save_refusals([FIRST.endpoint, SECOND.endpoint], [], LATER)
    second = two_devices.sent_times(REFUSED)
    two_devices.save_refusals([], [FIRST.endpoint], LATER)
    last = two_devices.sent_times(REFUSED)

    # Named by a digest, as an endpoint is a capability URL.
    in_full = [tag for tag in second if re.fullmatch(r"push-refused-[0-9a-f]{16}", tag)]
    assert first == {FIRST_REFUSED: NOW}
    assert second == {FIRST_REFUSED: NOW, SECOND_REFUSED: LATER}
    assert last == {SECOND_REFUSED: LATER}
    assert len(in_full) == 2


def test_a_refusal_already_kept_writes_nothing(two_devices: Store) -> None:
    two_devices.save_refusals([FIRST.endpoint], [], NOW)
    before = two_devices.path.read_bytes()

    two_devices.save_refusals([FIRST.endpoint], [SECOND.endpoint], LATER)

    after = two_devices.path.read_bytes()
    assert after == before


def test_a_refusal_goes_with_its_device(two_devices: Store) -> None:
    two_devices.save_refusals([FIRST.endpoint, SECOND.endpoint], [], NOW)

    two_devices.turn_off_device(FIRST.endpoint)
    # Taken out while a send to it was on its way, which then comes back refused.
    two_devices.save_refusals([FIRST.endpoint], [], LATER)
    without = two_devices.sent_tags(REFUSED)
    # On again, it starts with none, whether its browser gives it the same endpoint or not.
    two_devices.save_device(FIRST, LATER)
    two_devices.save_device(SECOND, LATER)
    again = two_devices.sent_tags(REFUSED)

    assert without == [SECOND_REFUSED]
    assert again == []


def test_no_device_gets_anything_since_the_last_of_them_was_refused(two_devices: Store) -> None:
    none = two_devices.reach().refused_since
    two_devices.save_refusals([FIRST.endpoint], [], NOW)
    one = two_devices.reach().refused_since
    two_devices.save_refusals([SECOND.endpoint], [], LATER)
    both = two_devices.reach().refused_since
    two_devices.turn_off_device(SECOND.endpoint)
    the_first_alone = two_devices.reach().refused_since
    two_devices.turn_off_device(FIRST.endpoint)
    no_device = two_devices.reach().refused_since

    assert (none, one, both) == (None, None, LATER)
    assert the_first_alone == NOW
    assert no_device is None


def test_an_empty_store_has_no_refusal_and_makes_no_file(store: Store) -> None:
    store.save_refusals([FIRST.endpoint], [SECOND.endpoint], NOW)
    reach = store.reach()
    made = store.path.exists()

    assert reach == Reach(devices=0, refused_since=None, dropped_at=None)
    assert not made


def test_a_locked_store_is_waited_for_as_long_as_it_is_told(
    two_devices: Store, store_waits: list[float]
) -> None:
    hurried = Store(two_devices.path, patience=0)
    with closing(sqlite3.connect(two_devices.path)) as other:
        other.execute("BEGIN EXCLUSIVE")
        store_waits.clear()

        with pytest.raises(StoreError, match="OperationalError"):
            hurried.reach()

    assert store_waits == [0]


# Times that are none: past what a date can hold, not a number, and in the year 1, which has
# no Eastern time to show.
@pytest.mark.parametrize("damaged", [2**60, -(2**60), "not a time", b"\xff", -62135596800])
def test_a_damaged_time_is_no_refusal_until_the_next_one(
    two_devices: Store, damaged: int | str | bytes
) -> None:
    two_devices.save_refusals([FIRST.endpoint, SECOND.endpoint], [], NOW)
    damage(two_devices, "UPDATE push_sent SET sent = ? WHERE tag = ?", (damaged, FIRST_REFUSED))

    since_damaged = two_devices.reach().refused_since
    two_devices.save_refusals([FIRST.endpoint], [], LATER)
    since_refused_again = two_devices.reach().refused_since
    damage(two_devices, "UPDATE push_sent SET sent = ? WHERE tag = ?", (damaged, FIRST_REFUSED))
    two_devices.save_refusals([], [FIRST.endpoint], LATER)
    left = two_devices.sent_tags(REFUSED)

    assert since_damaged is None
    assert since_refused_again == LATER
    # One that goes through ends it, whatever its time.
    assert left == [SECOND_REFUSED]


def test_when_the_last_device_was_dropped_is_kept(two_devices: Store) -> None:
    gone = [two_devices.drop_device(FIRST.endpoint, NOW)]
    one_left = two_devices.reach()
    gone.append(two_devices.drop_device(SECOND.endpoint, LATER))
    none_left = two_devices.reach()
    # Of two sends at once that find it gone, the second takes nothing out and changes nothing.
    gone.append(two_devices.drop_device(SECOND.endpoint, LATER + timedelta(hours=1)))
    again = two_devices.reach()

    assert gone == [True, True, False]
    assert one_left == Reach(devices=1)
    assert none_left == Reach(devices=0, dropped_at=LATER)
    assert again == none_left


def test_why_the_last_device_was_dropped_is_kept(two_devices: Store) -> None:
    two_devices.drop_device(FIRST.endpoint, NOW, unusable=True)
    one_left = two_devices.reach()
    two_devices.drop_device(SECOND.endpoint, LATER, unusable=True)
    none_left = two_devices.reach()
    two_devices.save_device(FIRST, LATER)
    two_devices.turn_off_device(FIRST.endpoint)
    turned_off = two_devices.reach()
    two_devices.save_device(FIRST, LATER)
    two_devices.drop_device(FIRST.endpoint, LATER)
    ended = two_devices.reach()

    assert one_left == Reach(devices=1)
    assert none_left == Reach(dropped_at=LATER, unusable=True)
    # Turning one on, or off in the app, ends it, and the next keeps its own reason.
    assert turned_off == Reach()
    assert ended == Reach(dropped_at=LATER)


def test_the_later_of_two_reasons_an_older_version_left_holds(two_devices: Store) -> None:
    two_devices.turn_off_device(SECOND.endpoint)
    two_devices.drop_device(FIRST.endpoint, NOW, unusable=True)
    # An older version, as after a rollback, leaves the tag it does not know beside its own.
    two_devices.save_sent(DROPPED, LATER)

    reach = two_devices.reach()

    assert reach == Reach(dropped_at=LATER)


def test_a_device_turned_on_ends_that_the_last_was_dropped(two_devices: Store) -> None:
    for device in (FIRST, SECOND):
        two_devices.drop_device(device.endpoint, NOW)

    two_devices.save_device(FIRST, LATER)
    on = two_devices.reach()
    kept = two_devices.sent_at(DROPPED)
    two_devices.turn_off_device(FIRST.endpoint)
    off = two_devices.reach()

    assert on == Reach(devices=1)
    assert kept is None
    assert off == Reach()


def test_a_device_turned_off_in_the_app_is_not_one_dropped(two_devices: Store) -> None:
    two_devices.drop_device(FIRST.endpoint, NOW)
    two_devices.turn_off_device(SECOND.endpoint)
    turned_off = two_devices.reach()
    # A send to it was on its way, and its push service then says that it has ended.
    late = two_devices.drop_device(SECOND.endpoint, LATER)
    after = two_devices.reach()

    assert turned_off == Reach()
    assert not late
    assert after == Reach()


def test_turning_off_a_device_that_was_dropped_ends_it_too(two_devices: Store) -> None:
    for device in (FIRST, SECOND):
        two_devices.drop_device(device.endpoint, NOW)

    # As from a page left open since before, which still has the button.
    there = two_devices.turn_off_device(SECOND.endpoint)
    reach = two_devices.reach()

    assert not there
    assert reach == Reach()


def test_a_device_dropped_takes_its_refusal_with_it(two_devices: Store) -> None:
    two_devices.save_refusals([FIRST.endpoint, SECOND.endpoint], [], NOW)

    two_devices.drop_device(FIRST.endpoint, LATER)
    one_left = two_devices.reach()
    two_devices.drop_device(SECOND.endpoint, LATER)
    none_left = two_devices.reach()
    refusals = two_devices.sent_tags(REFUSED)

    # The one left is refused still, which is said in place of the one dropped.
    assert one_left == Reach(devices=1, refused_since=NOW)
    assert none_left == Reach(dropped_at=LATER)
    assert refusals == []


def test_a_device_stays_when_that_it_was_dropped_cannot_be_kept(two_devices: Store) -> None:
    full = "BEFORE INSERT ON push_sent BEGIN SELECT RAISE(ABORT, 'full'); END"
    damage(two_devices, f"CREATE TRIGGER full {full}", ())
    two_devices.drop_device(FIRST.endpoint, NOW)

    with pytest.raises(StoreError, match="IntegrityError"):
        two_devices.drop_device(SECOND.endpoint, NOW)

    # It is one write, so the next send finds it gone again, and keeps when.
    left = two_devices.devices()
    assert left == [SECOND]


def test_an_empty_store_drops_no_device_and_makes_no_file(store: Store) -> None:
    dropped = store.drop_device(FIRST.endpoint, NOW)
    made = store.path.exists()

    assert not dropped
    assert not made


def test_a_store_an_older_version_wrote_to_since_is_read_right(two_devices: Store) -> None:
    for device in (FIRST, SECOND):
        two_devices.drop_device(device.endpoint, NOW)
    # As after a rollback: it turns a device on, and leaves the tag, which it does not know.
    damage(
        two_devices,
        "INSERT INTO push_devices (endpoint, p256dh, auth, added) VALUES (?, ?, ?, ?)",
        (FIRST.endpoint, FIRST.p256dh, FIRST.auth, 1),
    )
    on = two_devices.reach()
    two_devices.drop_device(FIRST.endpoint, LATER)
    dropped_again = two_devices.reach()
    with closing(sqlite3.connect(two_devices.path)) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]

    assert on == Reach(devices=1)
    assert dropped_again == Reach(dropped_at=LATER)
    # The layout is the one that version reads.
    assert version == 4


def test_nothing_else_the_store_does_takes_out_when_the_last_was_dropped(
    two_devices: Store,
) -> None:
    for device in (FIRST, SECOND):
        two_devices.drop_device(device.endpoint, NOW)

    two_devices.save_refusals([FIRST.endpoint], [SECOND.endpoint], LATER)
    two_devices.save_sent("push-wait-3f2a9c41d07e5b68-1", LATER, replacing="push-wait-")
    two_devices.save_backtest(LATER, "the app", "{}")
    two_devices.save_session("a hash", "a salt", LATER, LATER)
    two_devices.forget_sent("push-wait-3f2a9c41d07e5b68-1")

    reach = two_devices.reach()
    assert reach == Reach(dropped_at=NOW)


@pytest.mark.parametrize("damaged", [2**60, -(2**60), "not a time", b"\xff", -62135596800])
def test_a_damaged_time_is_no_device_dropped(
    two_devices: Store, damaged: int | str | bytes
) -> None:
    for device in (FIRST, SECOND):
        two_devices.drop_device(device.endpoint, NOW)
    damage(two_devices, "UPDATE push_sent SET sent = ? WHERE tag = ?", (damaged, DROPPED))

    reach = two_devices.reach()

    assert reach == Reach()


def test_a_table_whose_name_is_damaged_is_a_store_that_cannot_be_used(two_devices: Store) -> None:
    whole = two_devices.path.read_bytes()
    # As SQLite keeps the table's name, before what makes it.
    two_devices.path.write_bytes(whole.replace(b"tablepush_devices", b"tablepush\xffdevices"))

    with pytest.raises(StoreError, match="UnicodeDecodeError"):
        two_devices.devices()
    with pytest.raises(StoreError, match="UnicodeDecodeError"):
        two_devices.reach()


# Forms that logged a bet. `BetIn.form` in `api/reports.py` hands the store a hash of each,
# which these made-up strings stand in for, and `BetIn.bet_known_by` one of its bet.
BET = "made-up-bet"


def forms_kept(store: Store) -> list[str]:
    with closing(sqlite3.connect(store.path)) as connection:
        rows = connection.execute("SELECT form FROM logged_forms ORDER BY logged").fetchall()
    return [str(row[0]) for row in rows]


def test_a_form_that_logged_a_bet_is_found_with_its_bet_and_when(store: Store) -> None:
    store.save_logged_form("made-up-form", LoggedForm(7, BET, NOW))

    found = Store(store.path).find_logged_form("made-up-form")

    assert found == LoggedForm(7, BET, NOW)
    assert store.find_logged_form("another-form") is None


def test_a_form_that_logs_another_bet_is_kept_with_that_one(store: Store) -> None:
    store.save_logged_form("made-up-form", LoggedForm(7, BET, NOW))
    store.save_logged_form("made-up-form", LoggedForm(8, BET, NOW + timedelta(minutes=5)))

    assert store.find_logged_form("made-up-form") == LoggedForm(8, BET, NOW + timedelta(minutes=5))


def test_looking_for_a_form_makes_no_file(store: Store) -> None:
    assert store.find_logged_form("made-up-form") is None
    assert not store.path.exists()


def test_forms_are_dropped_a_day_after_as_another_is_kept(store: Store) -> None:
    store.save_logged_form("first", LoggedForm(1, BET, NOW))
    store.save_logged_form("second", LoggedForm(2, BET, NOW + timedelta(minutes=1)))

    store.save_logged_form("third", LoggedForm(3, BET, NOW + FORMS_KEPT_FOR))

    assert forms_kept(store) == ["second", "third"]


def test_only_the_last_forms_are_kept(store: Store) -> None:
    for number in range(KEPT_FORMS + 2):
        # Two in one second are told apart by which was kept first.
        store.save_logged_form(f"form-{number}", LoggedForm(number + 1, BET, NOW))

    kept = forms_kept(store)

    assert len(kept) == KEPT_FORMS
    assert not {"form-0", "form-1"} & set(kept)


def test_an_older_version_of_the_tool_still_reads_a_file_with_forms_in_it(store: Store) -> None:
    # The file as version 4 was first written, without the table.
    store.save_session("made-up-token-hash", "made-up-salt", NOW + timedelta(days=1), NOW)
    with closing(sqlite3.connect(store.path)) as connection:
        before = connection.execute("SELECT name FROM sqlite_master").fetchall()

    missing = store.find_logged_form("made-up-form")
    store.save_logged_form("made-up-form", LoggedForm(1, BET, NOW))

    with closing(sqlite3.connect(store.path)) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
    assert ("logged_forms",) not in before
    assert missing is None
    assert store.find_logged_form("made-up-form") == LoggedForm(1, BET, NOW)
    # That version refuses a file with a later one, logins and all, as after a rollback.
    assert version == 4


@pytest.mark.parametrize(
    "statement", ["UPDATE logged_forms SET bet = ?", "UPDATE logged_forms SET logged = ?"]
)
def test_a_form_kept_with_a_damaged_figure_is_as_good_as_gone(store: Store, statement: str) -> None:
    store.save_logged_form("made-up-form", LoggedForm(1, BET, NOW))
    damage(store, statement, ("damaged",))

    assert store.find_logged_form("made-up-form") is None
