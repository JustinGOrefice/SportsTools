"""Taking the promotions whose time has passed out of the promotions file.

The file is typed in by hand, so it is changed as little as it can be: a promotion that is
over goes with the comment lines just above it, and every other line stays as it was. The
file is rewritten only when what is left reads as exactly the promotions that should be
left. Otherwise it stays as it is, and the old promotions are left out of the report.
"""

import contextlib
import re
import shutil
import tempfile
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sportstools.promos.models import (
    AnyPromotion,
    PromoFileError,
    parse_promotions,
    read_promotions_file,
)

# The line that starts a promotion, which a comment may follow.
_START = re.compile(r"[ \t]*\[\[[ \t]*promotion[ \t]*\]\][ \t]*(?:#.*)?")


@dataclass(frozen=True)
class Pruned:
    # The promotions in the file. One whose time has passed is among them only when the
    # file could not be rewritten.
    promotions: Sequence[AnyPromotion]
    # The promotions taken out of the file.
    removed: Sequence[AnyPromotion] = ()


def prune_promotions(path: Path, now: datetime) -> Pruned:
    """The promotions in a file, once the ones whose time has passed are taken out of it."""
    text = read_promotions_file(path)
    left, pruned = cut_over(text, now)
    if pruned.removed and not write_file(path, left):
        return Pruned(parse_promotions(text))
    return pruned


def cut_over(text: str, now: datetime) -> tuple[str, Pruned]:
    """A promotions file's text without the promotions whose time has passed, and what that
    leaves and takes out.

    The text as it was when no promotion is over, or when the ones that are cannot be told
    apart from the rest. It writes nothing, so a change to the file can be made with it in
    one write.
    """
    promotions = parse_promotions(text)
    over = [index for index, promotion in enumerate(promotions) if not promotion.active(now)]
    left = take_out(text, promotions, over) if over else None
    if left is None:
        return text, Pruned(promotions)
    kept = [promotion for index, promotion in enumerate(promotions) if index not in over]
    return left, Pruned(kept, [promotions[index] for index in over])


def take_out(text: str, promotions: Sequence[AnyPromotion], indexes: Collection[int]) -> str | None:
    """A promotions file's text without the promotions at `indexes`, each with the comment
    lines just above it, and every other line as it was.

    `promotions` are the ones the text holds. None when the rest cannot be told apart from
    them, as when they are not each a `[[promotion]]` table, or would not read as exactly
    the promotions left.
    """
    head, blocks = split_blocks(text)
    if len(blocks) != len(promotions):
        return None
    left = head + "".join(block for index, block in enumerate(blocks) if index not in indexes)
    left = left.rstrip() + "\n" if left.strip() else ""
    kept = [promotion for index, promotion in enumerate(promotions) if index not in indexes]
    return left if parsed(left) == kept else None


def split_blocks(text: str) -> tuple[str, list[str]]:
    """A promotions file's text in parts: what comes before the first promotion, and each
    promotion's own lines.

    A promotion's lines are its `[[promotion]]` line, the comment lines just above it and
    every line after it up to the next promotion's.
    """
    lines = text.splitlines(keepends=True)
    starts = []
    for index, line in enumerate(lines):
        if _START.fullmatch(line.rstrip("\r\n")):
            first = index
            while first > 0 and lines[first - 1].lstrip().startswith("#"):
                first -= 1
            starts.append(first)
    if not starts:
        return text, []
    ends = [*starts[1:], len(lines)]
    head = "".join(lines[: starts[0]])
    return head, ["".join(lines[start:end]) for start, end in zip(starts, ends, strict=True)]


def parsed(text: str) -> list[AnyPromotion] | None:
    """The promotions in a promotions file's text. None when it cannot be read as one."""
    try:
        return parse_promotions(text)
    except PromoFileError:
        return None


def write_file(path: Path, text: str) -> bool:
    """Write the file anew, beside it and then over it, so it is never left half written.
    A file that is not there yet is made.

    False when it cannot be written, which leaves the file as it was. A file reached through
    a link is written where it really is, so the link stays a link to it.
    """
    partial: Path | None = None
    try:
        there = path.exists()
        path = path.resolve(strict=there)
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            newline="",
            dir=path.parent,
            prefix=f"{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            partial = Path(file.name)
            file.write(text)
        if there:
            shutil.copymode(path, partial)
        partial.replace(path)
    except OSError:
        if partial is not None:
            with contextlib.suppress(OSError):
                partial.unlink(missing_ok=True)
        return False
    return True
