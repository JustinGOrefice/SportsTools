import pytest

from sportstools.projections.baseline import Baseline
from sportstools.projections.model import UsageModel
from sportstools.projections.sources import (
    BASELINE,
    DEFAULT_SOURCE,
    DESCRIPTIONS,
    MODEL,
    SOURCES,
    SPREAD_SCALES,
    SPREAD_SETTINGS,
    UnknownSourceError,
    build_source,
    source_factory,
)
from tests.fakes import standard_dataset


def test_the_usage_model_is_the_default() -> None:
    assert DEFAULT_SOURCE == MODEL
    assert SOURCES == (BASELINE, MODEL)


def test_each_source_names_the_spread_setting_its_projections_carry() -> None:
    dataset = standard_dataset()

    assert set(SPREAD_SCALES) == set(SPREAD_SETTINGS) == set(SOURCES)
    for name in SOURCES:
        assert build_source(name, dataset).spread_scale == SPREAD_SCALES[name]
    assert SPREAD_SCALES == {BASELINE: 1.06, MODEL: 0.99}


def test_every_source_is_described() -> None:
    assert set(DESCRIPTIONS) == set(SOURCES)


def test_a_source_is_built_by_name() -> None:
    dataset = standard_dataset()

    assert isinstance(build_source(BASELINE, dataset), Baseline)
    model = build_source(MODEL, dataset)
    assert isinstance(model, UsageModel)
    assert model.dataset is dataset
    assert source_factory(MODEL) is UsageModel


def test_a_name_no_source_has_is_refused() -> None:
    with pytest.raises(UnknownSourceError, match="'magic' is not a projection source") as raised:
        source_factory("magic")

    assert "Set SPORTSTOOLS_PROJECTIONS to baseline or model." in str(raised.value)
