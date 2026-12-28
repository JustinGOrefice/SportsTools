"""A team's rookie picks and what they are worth, in words: for the terminal's values and
trades, and in the pieces the web app shows them in.

Everything shown comes from the owner's leagues, so the output is real league data and
belongs outside the repository.
"""

from collections.abc import Sequence

from sportstools.values.picks import DRAFTS_AHEAD, PickValue, TeamPicks, ordinal

# The title of the owner's picks, and those of their figures.
PICKS_TITLE = "Your rookie picks"
PICK_FIGURES = ("Later", "Lowest", "Highest")

# The least worth that does not show as 0.0.
LEAST_SHOWN = 0.05

# Shown wherever a pick has a value: what the figure is, and then how far to trust it. What the
# second says comes from checking `rookies.py` against past drafts, which ROADMAP.md records.
HOW_PICKS_COUNT = (
    "A rookie pick's Later is what the rookies taken there in an average draft are worth over "
    "a replacement player in their whole careers, on the scale of a player's Later, so the two "
    "can be set against each other. Until the next draft's order is set, its picks count where "
    "they are likely to fall, taking the draft to go in the reverse of the regular season's "
    "standings, the worst record first, which Sleeper does not say: each place counts by the "
    "chance the pick's first team finishes there. A pick of a later draft, or of the next where "
    "the standings cannot be read, could fall anywhere in its round, so it counts the plain "
    "average over the round. A pick two or three drafts away counts like one in the next, and "
    "none adds anything this season."
)
RANGE_NOTE = (
    "Lowest is what a pick is worth at the latest place it may fall, and Highest at the earliest."
)
PICKS_CAUTION = (
    "A pick's worth is an average over very different careers: about half of the rookies taken "
    "around the 8th pick added nothing in their first five seasons. The first pick is worth what "
    "it shows or more, and is the least certain. In past drafts the rookies taken with the first "
    "12 picks went on to add more than players of about the same value did, most of all beside "
    "running backs, receivers and tight ends, and those taken later about as much. A rookie takes "
    "a roster spot once he is drafted, which his pick's worth does not count."
)

# Shown beside a pick, and wherever only the seasons to come count.
PICKS_NOTE = (
    "A player who has yet to play in the NFL has no points a game here. Once a rookie draft is "
    "over, a rookie taken in it counts what his pick is worth until he plays, and one picked up "
    "as a free agent counts nothing."
)

# The notes for a trade with a pick in it, and for a table of picks.
TRADE_NOTES = (HOW_PICKS_COUNT, PICKS_CAUTION, PICKS_NOTE)
TABLE_NOTES = (f"{HOW_PICKS_COUNT} {RANGE_NOTE}", PICKS_CAUTION, PICKS_NOTE)


def figures(value: PickValue) -> list[str]:
    """A pick's later value, and the least and the most it may be: "-" for both once its
    place in the round is known, or the standings leave it one."""
    if value.pick.place is not None or value.pick.likely_place is not None:
        return [f"{value.later:+.1f}", "-", "-"]
    return [f"{value.later:+.1f}", f"{value.lowest:+.1f}", f"{value.highest:+.1f}"]


def picks_table(picks: TeamPicks) -> tuple[list[str], list[list[str]]] | None:
    """The owner's picks as a table: its header, and a row for each. None without any."""
    if not picks.values:
        return None
    rows = [[value.pick.described, *figures(value)] for value in picks.values]
    return ["Pick", *PICK_FIGURES], rows


def picks_lines(picks: TeamPicks) -> list[str]:
    """What the owner's picks are worth in all, and why any have no value here."""
    if picks.values:
        total = sum(value.later for value in picks.values)
        count = len(picks.values)
        said = "Your pick is" if count == 1 else f"Your {count} picks are"
        return [f"{said} worth {total:+.1f} in all.", *picks.missing]
    if picks.missing:
        return list(picks.missing)
    return [f"You have no pick in the next {DRAFTS_AHEAD} rookie drafts."]


def range_lines(values: Sequence[PickValue]) -> list[str]:
    """How far each pick in a trade may be from the average it counts.

    A pick whose place comes from the standings gets a line of its own. Any other whose place
    is not known shares a line for its round, because a round is worth the same in every draft.
    """
    lines = [_likely(value) for value in values if value.pick.from_standings]
    ranges = {
        value.pick.round: value
        for value in values
        if value.pick.place is None and not value.pick.from_standings
    }
    lines += [
        f"A round {number} pick counts the average over its round, from {value.lowest:+.1f} to "
        f"{value.highest:+.1f} by where it falls."
        if value.highest >= LEAST_SHOWN
        else f"A round {number} pick adds nothing here, wherever in its round it falls."
        for number, value in sorted(ranges.items())
    ]
    return lines


def _likely(value: PickValue) -> str:
    """Where a pick whose place comes from the standings may fall, and what that is worth."""
    pick = value.pick
    places = [place for place, chance in pick.chances if chance > 0]
    if len(places) == 1:
        return (
            f"The {pick.full_name} counts the {ordinal(places[0])} place in its round, "
            f"where {pick.team}'s place in the standings puts it."
        )
    return (
        f"The {pick.full_name} counts where {pick.team}'s place in the standings may put it, "
        f"from the {ordinal(min(places))} to the {ordinal(max(places))} place in its round: "
        f"from {value.lowest:+.1f} to {value.highest:+.1f}."
    )
