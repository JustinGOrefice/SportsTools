import pytest

from sportstools.projections.baseline import Baseline
from sportstools.projections.defence import DefenceModel
from sportstools.projections.model import UsageModel
from sportstools.projections.sources import (
    BASELINE,
    DEFAULT_SOURCE,
    DESCRIPTIONS,
    FULL_POINT_SPREAD_SCALES,
    FULL_POINT_SPREAD_SETTINGS,
    MODEL,
    SOURCES,
    SPREAD_SCALES,
    SPREAD_SETTINGS,
    UnknownSourceError,
    build_source,
    source_factory,
)
from tests.fakes import standard_dataset, with_defences


@pytest.mark.parametrize("name", SOURCES)
def test_each_source_hands_team_defences_to_the_defence_model(name: str) -> None:
    plain = standard_dataset()
    dataset = with_defences(plain)

    projections = build_source(name, dataset).project_week(2026, 15)

    defences = {key: found for key, found in projections.items() if found.position == "DEF"}
    assert defences
    assert defences == DefenceModel(dataset).project_week(2026, 15)
    # The players are projected as they were without the defences.
    players = {key: found for key, found in projections.items() if found.position != "DEF"}
    assert players == build_source(name, plain).project_week(2026, 15)
    averages = build_source(name, dataset).project_average(2026, 15)
    assert {found.position for found in averages.values()} >= {"DEF", "WR"}


def test_the_usage_model_is_the_default() -> None:
    assert DEFAULT_SOURCE == MODEL
    assert SOURCES == (BASELINE, MODEL)


def test_each_source_names_the_spread_setting_its_projections_carry() -> None:
    dataset = standard_dataset()

    assert set(SPREAD_SCALES) == set(SPREAD_SETTINGS) == set(SOURCES)
    for name in SOURCES:
        assert build_source(name, dataset).spread_scale == SPREAD_SCALES[name]
    assert SPREAD_SCALES == {BASELINE: 1.06, MODEL: 0.99}


def test_each_source_names_its_setting_for_a_full_point_a_catch() -> None:
    dataset = standard_dataset()

    assert set(FULL_POINT_SPREAD_SCALES) == set(FULL_POINT_SPREAD_SETTINGS) == set(SOURCES)
    for name in SOURCES:
        source = build_source(name, dataset)
        assert source.full_point_spread_scale == FULL_POINT_SPREAD_SCALES[name]
    assert FULL_POINT_SPREAD_SCALES == {BASELINE: 1.06, MODEL: 1.03}
    # The baseline keeps one setting for every scoring.
    assert FULL_POINT_SPREAD_SETTINGS == {
        BASELINE: "BASELINE_SPREAD_SCALE",
        MODEL: "MODEL_FULL_POINT_SPREAD_SCALE",
    }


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
