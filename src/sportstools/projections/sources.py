"""The projection sources there are to choose from, by name.

The usage model is the default: on held-out seasons its projections missed by less than
the baseline's and its lineups scored more (ROADMAP.md, Phase 7). `SPORTSTOOLS_PROJECTIONS`
in `.env` chooses another for the weekly commands and the web service, and `--source`
chooses one for a single run.
"""

from collections.abc import Callable, Mapping

from sportstools.projections.base import ProjectionSource
from sportstools.projections.baseline import Baseline
from sportstools.projections.model import UsageModel
from sportstools.projections.models import Dataset
from sportstools.projections.spread import (
    BASELINE_SPREAD_SCALE,
    MODEL_FULL_POINT_SPREAD_SCALE,
    MODEL_SPREAD_SCALE,
)

BASELINE = "baseline"
MODEL = "model"
DEFAULT_SOURCE = MODEL

# Builds a source from the data it may see.
SourceFactory = Callable[[Dataset], ProjectionSource]

FACTORIES: Mapping[str, SourceFactory] = {BASELINE: Baseline, MODEL: UsageModel}
SOURCES = tuple(FACTORIES)

# Each source's spread setting, which its projections carry as `spread_scale`.
SPREAD_SCALES: Mapping[str, float] = {BASELINE: BASELINE_SPREAD_SCALE, MODEL: MODEL_SPREAD_SCALE}

# The name of each source's spread setting in `spread.py`.
SPREAD_SETTINGS: Mapping[str, str] = {
    BASELINE: "BASELINE_SPREAD_SCALE",
    MODEL: "MODEL_SPREAD_SCALE",
}

# The same for a player whose catch scores a full point, which its projections carry as
# `full_point_spread_scale`. The baseline has one setting for every scoring.
FULL_POINT_SPREAD_SCALES: Mapping[str, float] = {
    BASELINE: BASELINE_SPREAD_SCALE,
    MODEL: MODEL_FULL_POINT_SPREAD_SCALE,
}
FULL_POINT_SPREAD_SETTINGS: Mapping[str, str] = {
    BASELINE: "BASELINE_SPREAD_SCALE",
    MODEL: "MODEL_FULL_POINT_SPREAD_SCALE",
}

# Each source, as the end of "Projections: ...".
DESCRIPTIONS: Mapping[str, str] = {
    BASELINE: "the baseline, an average of each player's recent games",
    MODEL: "the usage model, built from snaps, targets, carries, the matchup and team totals",
}


class UnknownSourceError(ValueError):
    """A projection source was asked for by a name that none has."""


def source_factory(name: str) -> SourceFactory:
    """What builds the source called `name`. Raises UnknownSourceError for no such name."""
    try:
        return FACTORIES[name]
    except KeyError:
        known = " or ".join(SOURCES)
        raise UnknownSourceError(
            f"{name!r} is not a projection source. Set SPORTSTOOLS_PROJECTIONS to {known}."
        ) from None


def build_source(name: str, dataset: Dataset) -> ProjectionSource:
    """The source called `name`, reading `dataset`."""
    return source_factory(name)(dataset)
