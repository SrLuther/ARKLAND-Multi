import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vendor"))
import structure_limits_control as control


def configuration(extra=None):
    row = {"Blueprint": "/Game/Mods/Test/Auto.Auto", "LEG": 5, "Name": "Auto"}
    if extra is not None:
        row["LEE"] = extra
    return {"LPG": 1000, "ExtraPercentage": 25, "SpecificBlueprints": [row]}


@pytest.mark.parametrize("extra", [0, 2, 5, 100])
def test_custom_extra_survives_validation_and_applied_comparison(extra):
    result = control.validate_configuration(configuration(extra))
    assert result["ExtraPercentage"] == 25
    assert result["SpecificBlueprints"][0]["LEE"] == extra
    assert control._blueprints_equal(result, copy.deepcopy(result))
    assert not control._blueprints_equal(result, control.validate_configuration(configuration()))


def test_omitted_or_null_extra_keeps_automatic_mode():
    original = configuration()
    expected = control.validate_configuration(original)
    assert "LEE" not in expected["SpecificBlueprints"][0]
    original["SpecificBlueprints"][0]["LEE"] = None
    assert control.validate_configuration(original) == expected


@pytest.mark.parametrize("extra", [-1, 1.5, True, "5", 1000000001])
def test_invalid_extra_rejected(extra):
    with pytest.raises(ValueError, match="LEE"):
        control.validate_configuration(configuration(extra))


def test_same_displayed_extra_is_still_distinct_from_automatic():
    automatic = control.validate_configuration(configuration())
    explicit = control.validate_configuration(configuration(2))
    assert not control._blueprints_equal(automatic, explicit)
    explicit["SpecificBlueprints"][0]["LEE"] = 5
    assert not control._blueprints_equal(control.validate_configuration(configuration(2)), explicit)
