"""Taking promotions whose time has passed out of a made-up promotions file."""

import os
import stat
from datetime import UTC, datetime
from pathlib import Path

import pytest

from sportstools.promos import prune
from sportstools.promos.models import PromoFileError, parse_promotions
from sportstools.promos.prune import cut_over, prune_promotions, split_blocks

NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)


def bonus_bet(name: str, expires: str) -> str:
    return (
        "[[promotion]]\n"
        f'name = "{name}"\n'
        'book = "fanduel"\n'
        'kind = "bonus_bet"\n'
        "amount = 10\n"
        f"expires = {expires}\n"
    )


OLD = bonus_bet("Old bet", "2026-12-06")
NEW = bonus_bet("New bet", "2026-12-20")
LATER = bonus_bet("Later bet", "2026-12-27")


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "promos.toml"


def names(text: str) -> list[str]:
    return [promotion.name for promotion in parse_promotions(text)]


def test_split_blocks_gives_each_promotion_the_comments_just_above_it() -> None:
    head = "# My promotions.\n\n"
    first = f"# The old one.\n# Two lines on it.\n{OLD}\n"
    second = f"[[promotion]]  # a note\n{NEW.removeprefix('[[promotion]]\n')}"

    assert split_blocks(head + first + second) == (head, [first, second])
    assert split_blocks("# Nothing yet.\n") == ("# Nothing yet.\n", [])


def test_a_promotion_that_is_over_goes_and_the_rest_stays_as_typed(path: Path) -> None:
    path.write_text(f"# Mine.\n\n# Old.\n{OLD}\n# New.\n{NEW}\n# Later.\n{LATER}", "utf-8")

    pruned = prune_promotions(path, NOW)

    assert [promotion.name for promotion in pruned.promotions] == ["New bet", "Later bet"]
    assert [promotion.name for promotion in pruned.removed] == ["Old bet"]
    assert path.read_text(encoding="utf-8") == f"# Mine.\n\n# New.\n{NEW}\n# Later.\n{LATER}"
    # The file written beside it took its place, and nothing else is left there.
    assert [file.name for file in path.parent.iterdir()] == ["promos.toml"]


def test_the_last_promotion_going_leaves_no_blank_lines_at_the_end(path: Path) -> None:
    path.write_text(f"{NEW}\n\n# Old.\n{OLD}\n\n", "utf-8")

    prune_promotions(path, NOW)

    assert path.read_text(encoding="utf-8") == NEW


def test_a_file_with_every_promotion_over_is_left_empty(path: Path) -> None:
    path.write_text(OLD, "utf-8")

    pruned = prune_promotions(path, NOW)

    assert pruned.promotions == []
    assert path.read_text(encoding="utf-8") == ""


def test_a_file_with_nothing_over_is_not_written(path: Path) -> None:
    # Written anew, its blank lines at the end would be trimmed.
    path.write_text(f"{NEW}\n\n\n", "utf-8")

    pruned = prune_promotions(path, NOW)

    assert [promotion.name for promotion in pruned.promotions] == ["New bet"]
    assert pruned.removed == ()
    assert path.read_text(encoding="utf-8") == f"{NEW}\n\n\n"


def test_cutting_a_file_s_text_gives_what_is_left_to_write() -> None:
    left, pruned = cut_over(f"{NEW}\n# Old.\n{OLD}", NOW)

    assert left == NEW
    assert [promotion.name for promotion in pruned.promotions] == ["New bet"]
    assert [promotion.name for promotion in pruned.removed] == ["Old bet"]


def test_text_with_nothing_over_is_given_back_as_it_was() -> None:
    left, pruned = cut_over(f"{NEW}\n\n\n", NOW)

    assert left == f"{NEW}\n\n\n"
    assert [promotion.name for promotion in pruned.promotions] == ["New bet"]
    assert pruned.removed == ()


@pytest.mark.skipif(
    os.name == "nt", reason="Windows keeps no POSIX modes: chmod only sets or clears read-only"
)
def test_the_file_keeps_its_permissions(path: Path) -> None:
    path.write_text(OLD + NEW, "utf-8")
    path.chmod(0o640)

    prune_promotions(path, NOW)

    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    assert [file.name for file in path.parent.iterdir()] == ["promos.toml"]


def link_to(link: Path, target: Path) -> None:
    """Make `link` a link to `target`, or skip the test where this account may not.

    Windows lets an account make a link only in Developer Mode or as an administrator, and
    refuses otherwise (WinError 1314). Anywhere else a link that cannot be made is a fault.
    """
    try:
        link.symlink_to(target)
    except OSError as error:
        if os.name != "nt":
            raise
        pytest.skip(f"this account cannot make a link on Windows: {error}")


def test_a_file_reached_through_a_link_is_rewritten_where_it_is(tmp_path: Path) -> None:
    # A promotions file kept in another folder, such as a synced one, and linked to.
    (tmp_path / "synced").mkdir()
    target = tmp_path / "synced" / "promos.toml"
    target.write_text(OLD + NEW, "utf-8")
    link = tmp_path / "promos.toml"
    link_to(link, target)

    pruned = prune_promotions(link, NOW)

    assert [promotion.name for promotion in pruned.removed] == ["Old bet"]
    assert link.is_symlink()
    assert link.resolve() == target
    assert target.read_text(encoding="utf-8") == NEW
    assert sorted(file.name for file in tmp_path.rglob("*")) == [
        "promos.toml",
        "promos.toml",
        "synced",
    ]


def test_a_cut_that_would_change_another_promotion_leaves_the_file_alone(path: Path) -> None:
    # The new bet's terms end on a line that starts with #, just above the old bet. Cut
    # with the old bet, the terms would lose their closing quotes.
    text = f'{NEW}terms = """\nOne bet.\n# not a comment"""\n{OLD}'
    path.write_text(text, "utf-8")

    pruned = prune_promotions(path, NOW)

    assert [promotion.name for promotion in pruned.promotions] == ["New bet", "Old bet"]
    assert pruned.removed == ()
    assert path.read_text(encoding="utf-8") == text


@pytest.mark.parametrize(
    "step", [(prune.tempfile, "NamedTemporaryFile"), (prune.shutil, "copymode")]
)
def test_a_file_that_cannot_be_written_is_left_as_it_was(
    path: Path, monkeypatch: pytest.MonkeyPatch, step: tuple[object, str]
) -> None:
    path.write_text(OLD + NEW, "utf-8")

    def refuse(*_: object, **__: object) -> None:
        raise PermissionError

    monkeypatch.setattr(*step, refuse)
    pruned = prune_promotions(path, NOW)

    assert names(path.read_text(encoding="utf-8")) == ["Old bet", "New bet"]
    assert pruned.removed == ()
    # The half-made copy beside it is cleaned up.
    assert [file.name for file in path.parent.iterdir()] == ["promos.toml"]


def test_a_file_with_problems_is_still_an_error(path: Path) -> None:
    path.write_text(OLD + "stake = 5\n", "utf-8")

    with pytest.raises(PromoFileError, match="the promotions file has problems"):
        prune_promotions(path, NOW)
