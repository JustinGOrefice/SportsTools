"""Adding a promotion to the promotions file, and taking one out, as the web app's form does.

The file is typed in by hand, so it is changed as little as it can be, as `prune.py`
changes it. A promotion added goes at the end, as a `[[promotion]]` table of its own with
its settings in the order `promos.example.toml` gives them. One taken out goes with the
comment lines just above it. Either also takes out the promotions whose time has passed,
in the same write, and says which. Every other line stays as it was, and the file is
written only when what it would then hold reads as exactly the promotions it should,
never half written.

A promotion is given by its settings, named as the file names them. It is written out as
TOML first and read back from that text, so what is checked is what the file will say.
"""

import math
import re
import tomllib
from collections.abc import Iterator, Mapping, Sequence
from datetime import date, datetime
from pathlib import Path

from pydantic import ValidationError
from pydantic_core import ErrorDetails

from sportstools.promos.models import (
    KINDS,
    AnyPromotion,
    PromoFileError,
    Promotion,
    parse_promotions,
    read_promotions_file,
    validate_promotion,
)
from sportstools.promos.prune import cut_over, parsed, take_out, write_file
from sportstools.promos.report import expiry_remarks, listing, when

# The settings whose value is a moment: a day alone, or a day and a time, in Eastern time
# unless it says otherwise.
MOMENTS = frozenset({"expires", "kickoff_from", "kickoff_to"})

# Where the settings go in the table: these first, then the kind's own, then the limits
# every kind has, then these last, as in `promos.example.toml`.
_FIRST = ("name", "book", "kind")
_LAST = ("expires", "terms")

# A key TOML takes without quotes.
_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")

# The characters a TOML string spells with a backslash.
_ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\t": "\\t",
    "\n": "\\n",
    "\f": "\\f",
    "\r": "\\r",
}
_DELETE = 0x7F
_SURROGATES = range(0xD800, 0xE000)

# The largest whole number a float holds exactly, below which one is written without its
# decimal point.
_EXACT = 2**53


class PromoEntryError(PromoFileError):
    """A promotion typed in that cannot be used, with each problem as its checks found it.

    Its message names the settings, as the file's own refusals do. A form says the problems
    in words of its own, from `issues`.
    """

    def __init__(self, issues: Sequence[ErrorDetails]) -> None:
        self.issues = list(issues)
        problems = []
        for issue in self.issues:
            setting = ".".join(str(part) for part in issue["loc"][1:])
            message = issue["msg"].removeprefix("Value error, ")
            problems.append(f"{setting}: {message}" if setting else message)
        super().__init__("the promotion cannot be added:\n  " + "\n  ".join(problems))


def add_promotion(path: Path, settings: Mapping[str, object], now: datetime) -> str:
    """Add a promotion to the end of the promotions file, and say what was added.

    `settings` are the promotion's, named as the file names them. A value left out, or
    None, is left out of the file, so the file's default holds. A file that is not there
    yet is made. A promotion that is over already, or whose name another promotion in the
    file has, is not added. The ones in the file that are over are taken out first, so a
    promotion a book offers again can be added under the name it had.
    """
    block, promotion = entry(settings)
    if over := _over(promotion, now):
        raise PromoFileError(f"{promotion.name} {over}, so it was not added")
    text, pruned = cut_over(_text(path), now)
    if any(_same_name(each.name, promotion.name) for each in pruned.promotions):
        raise PromoFileError(
            f"the promotions file has a promotion named {promotion.name!r} already. Give this "
            "one another name"
        )
    added = f"{text.rstrip()}\n\n{block}" if text.strip() else block
    if parsed(added) != [*pruned.promotions, promotion]:
        raise PromoFileError(
            "the promotion could not be added at the end of the promotions file as the file is "
            "laid out. Add it in the file"
        )
    _write(path, added)
    said = ["Added to the promotions file:", *listing([promotion], now)]
    return "\n".join(said + expiry_remarks(pruned.removed))


def remove_promotion(path: Path, name: str, now: datetime) -> str:
    """Take the promotion with this name out of the promotions file, and say which it was.

    The name is matched without regard to case, as the report's checks match it. One that
    is over can share its name with one that is not, and then the page lists only the
    other, so that is the one meant. Those that are over are taken out with it.
    """
    text = read_promotions_file(path)
    promotions = parse_promotions(text)
    found = [index for index, each in enumerate(promotions) if _same_name(each.name, name)]
    if not found:
        raise PromoFileError(f"no promotion in the promotions file is named {name!r}")
    found = [index for index in found if promotions[index].active(now)] or found
    if len(found) > 1:
        raise PromoFileError(
            f"{len(found)} promotions in the promotions file are named {name!r}, so which to "
            "take out cannot be told. Take it out in the file"
        )
    left = take_out(text, promotions, found)
    if left is None:
        raise PromoFileError(
            f"{name} could not be told apart from the rest of the promotions file, which is "
            "not laid out as one [[promotion]] table to each promotion. Take it out in the file"
        )
    left, pruned = cut_over(left, now)
    _write(path, left)
    (index,) = found
    said = ["Removed from the promotions file:", *listing([promotions[index]], now)]
    return "\n".join(said + expiry_remarks(pruned.removed))


def entry(settings: Mapping[str, object]) -> tuple[str, AnyPromotion]:
    """A promotion's `[[promotion]]` table, and the promotion it reads as.

    A promotion that cannot be used raises `PromoEntryError`, with what its checks found.
    """
    block = toml_table(settings)
    try:
        (table,) = tomllib.loads(block)["promotion"]
    except (tomllib.TOMLDecodeError, KeyError, ValueError) as error:
        # The table is written here, so it always reads: this is a fault in the writing.
        raise PromoFileError(f"the promotion could not be written as TOML ({error})") from None
    try:
        return block, validate_promotion(table)
    except ValidationError as error:
        raise PromoEntryError(error.errors()) from None


def toml_table(settings: Mapping[str, object]) -> str:
    """A promotion's settings as a `[[promotion]]` table of the promotions file."""
    lines = ["[[promotion]]"]
    for setting in _in_order(settings):
        value = settings[setting]
        if value is not None:
            lines.append(f"{_key(setting)} = {_value(setting, value)}")
    return "\n".join(lines) + "\n"


def _in_order(settings: Mapping[str, object]) -> list[str]:
    """The settings in the order the example file gives them, any it does not know last."""
    kind = settings.get("kind")
    model = KINDS.get(kind) if isinstance(kind, str) else None
    shared = list(Promotion.model_fields)
    own = [name for name in model.model_fields if name not in shared] if model else []
    limits = [name for name in shared if name not in _FIRST + _LAST]
    # Each name once: `kind` is a kind's own setting as well as one of the first.
    order = list(dict.fromkeys([*_FIRST, *own, *limits, *_LAST]))
    return [name for name in order if name in settings] + [
        name for name in settings if name not in order
    ]


def _key(name: str) -> str:
    return name if _BARE_KEY.fullmatch(name) else _string(name)


def _value(setting: str, value: object) -> str:
    """A value as TOML writes it: a list as an array, and a mapping as an inline table."""
    if isinstance(value, list | tuple):
        return "[" + ", ".join(_value(setting, item) for item in _present(setting, value)) + "]"
    if isinstance(value, Mapping):
        pairs = [
            f"{_key(str(key))} = {_value(setting, item)}"
            for key, item in value.items()
            if item is not None
        ]
        return "{ " + ", ".join(pairs) + " }" if pairs else "{}"
    return _scalar(setting, value)


def _scalar(setting: str, value: object) -> str:
    """One value as TOML writes it. A moment typed as text is written as a date or a time."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return _number(value)
    if isinstance(value, str):
        moment = _moment(value) if setting in MOMENTS else None
        return _string(value) if moment is None else _toml_moment(moment)
    if isinstance(value, date):
        return _toml_moment(value)
    raise PromoFileError(f"{setting}: {type(value).__name__} is not a value the file can hold")


def _present(setting: str, values: Sequence[object]) -> Iterator[object]:
    """The items of a list. TOML has no empty value, so a list holds none."""
    for item in values:
        if item is None:
            raise PromoFileError(f"{setting}: a list cannot hold an empty value")
        yield item


def _number(value: float) -> str:
    if math.isnan(value):
        return "nan"
    if math.isinf(value):
        return "inf" if value > 0 else "-inf"
    if value.is_integer() and abs(value) < _EXACT:
        return str(int(value))
    return repr(value)


def _string(text: str) -> str:
    """Text as a TOML string, on one line."""
    spelled = []
    for character in text:
        code = ord(character)
        if character in _ESCAPES:
            spelled.append(_ESCAPES[character])
        elif code in _SURROGATES:
            raise PromoFileError("the text holds a character that cannot be written to the file")
        elif code < ord(" ") or code == _DELETE:
            spelled.append(f"\\u{code:04x}")
        else:
            spelled.append(character)
    return '"' + "".join(spelled) + '"'


def _moment(text: str) -> date | datetime | None:
    """A day, as in 2026-12-20, or a day and a time, as in 2026-12-20T19:00. None for
    text that is neither, which is written as text, for the checks to refuse."""
    typed = text.strip()
    try:
        return datetime.fromisoformat(typed) if "T" in typed else date.fromisoformat(typed)
    except ValueError:
        return None


def _toml_moment(moment: date | datetime) -> str:
    if not isinstance(moment, datetime):
        return moment.isoformat()
    moment = moment.replace(microsecond=0)
    return moment.isoformat(timespec="seconds")


def _over(promotion: AnyPromotion, now: datetime) -> str | None:
    """Why a promotion can no longer be used, or None while it can."""
    if promotion.expires is not None and now > promotion.expires:
        return f"expired {when(promotion.expires, now.tzinfo, now)}"
    if promotion.kickoff_to is not None and now > promotion.kickoff_to:
        return f"is for games that kicked off by {when(promotion.kickoff_to, now.tzinfo, now)}"
    return None


def _same_name(one: str, other: str) -> bool:
    return one.strip().casefold() == other.strip().casefold()


def _text(path: Path) -> str:
    """The promotions file's text, or none when there is no file yet."""
    if not path.exists():
        return ""
    return read_promotions_file(path)


def _write(path: Path, text: str) -> None:
    if not write_file(path, text):
        raise PromoFileError(f"the promotions file at {path} could not be written")
