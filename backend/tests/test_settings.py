import re

import numpy as np
import pytest

from lifegenes.environment import set_default_params
from lifegenes.settings import FIELDS, SCHEMA, apply_settings, read_settings, validate
from lifegenes.state import ENVP_DTYPE


def envp_defaults():
    envp = np.zeros(1, dtype=ENVP_DTYPE)
    set_default_params(envp)
    return envp


def test_schema_fields_map_to_envp():
    keys = [f["key"] for tab in SCHEMA for g in tab["groups"] for f in g["fields"]]
    assert len(keys) == len(set(keys)) == len(FIELDS)
    assert [t["title"] for t in SCHEMA] == [
        "Substance", "Environment", "Seasons", "Biology", "Biology (2)", "Biology (3)"]
    for key, f in FIELDS.items():
        base = re.sub(r"_\d$", "", key)
        assert base in ENVP_DTYPE.names, key
        if "when" in f:
            assert f["when"]["key"] in FIELDS


def test_defaults_read_back():
    v = read_settings(envp_defaults())
    assert v["StartCO"] == 30 and v["Diff"] == 0.03 and v["BIOBirthEnergy"] == 250
    assert v["isDiffusion"] is True and v["DiffON_2"] is True and v["Gravity"] is False
    assert v["BIOTempPenalty"] == 1 and v["DNAFoodTypeOn_3"] is True
    # a harsher world than Delphi's FormShow (user decisions, 2026-09-26 and 2026-09-29)
    assert (v["Temp_Down"], v["Sun_Down"]) == (10, 0)
    assert v["BIOVirusVictimLifeDec"] == 3                # 2 from 2026-09-29 to 2026-10-15
    assert v["isSeason"] is True and (v["SeasonTemp"], v["SeasonSun"], v["SeasonIts"]) == (2, 2, 2000)


def test_apply_without_changes_keeps_the_defaults():
    envp = envp_defaults()
    before = envp.copy()
    apply_settings(envp, {})
    assert envp.tobytes() == before.tobytes()


def test_form_clamps_to_the_sliders():
    envp = envp_defaults()
    P = envp[0]
    P["StartCO"] = 63          # RandomParams goes up to 63, the slider to 50
    P["Diff"] = 0.001
    P["BIOTempPenalty"] = 7
    v = read_settings(envp)
    assert v["StartCO"] == 50 and v["Diff"] == 0.001 and v["BIOTempPenalty"] == 3
    P["Diff"] = 0.034
    assert read_settings(envp)["Diff"] == 0.03
    apply_settings(envp, {"StartO": 3})
    assert P["StartCO"] == 50 and P["StartO"] == 3


@pytest.mark.parametrize("changes, error", [
    ({"Nope": 1}, "unknown"),
    ({"StartCO": 51}, "from 0 to 50"),
    ({"StartCO": 2.5}, "integer"),
    ({"StartCO": True}, "number"),
    ({"isSeason": 1}, "true or false"),
    ({"Diff": 0.025}, "one of"),
    ({"SeasonIts": 700}, "one of"),
])
def test_validate_rejects(changes, error):
    with pytest.raises(ValueError, match=error):
        validate(changes)


def test_validate_normalizes():
    assert validate({"StartCO": 5.0, "Diff": 0.02, "DNAFoodTypeOn_0": False}) == {
        "StartCO": 5, "Diff": 0.02}  # the CO -> O food type is read-only


def test_seasons_are_read_only_when_on():
    envp = envp_defaults()
    P = envp[0]
    P["isSeason"] = False
    apply_settings(envp, {"SeasonSun": 7, "SeasonIts": 200})
    assert P["SeasonSun"] == 2 and P["SeasonIts"] == 2000   # hidden fields: not collected
    apply_settings(envp, {"isSeason": True, "SeasonSun": 7, "SeasonIts": 200})
    assert P["isSeason"] and P["SeasonSun"] == 7 and P["SeasonIts"] == 200


def test_gravity_predators_and_diffusion_switches():
    envp = envp_defaults()
    P = envp[0]
    apply_settings(envp, {"Gravity": True, "DNAFoodTypeOn_3": False, "DiffON_2": False,
                          "isDiffusion": False})
    assert P["Gravity"] == 30 and not P["isDiffusion"] and list(P["DiffON"]) == [0, 1, 0, 1]
    assert list(P["DNAFoodTypeOn"]) == [1, 1, 1, 0, 0, 1, 0]
    P["Gravity"] = 45           # an existing strength is kept while the box stays checked
    apply_settings(envp, {})
    assert P["Gravity"] == 45
    apply_settings(envp, {"Gravity": False})
    assert P["Gravity"] == 0


def test_enabled_by_other_fields():
    # Delphi bug #31 (fixed): Dispersion follows "Random filling", not its visibility.
    assert FIELDS["BIODevMax"]["when"] == {"key": "isDev", "values": [True]}
    # Delphi bug #32 (fixed): "Pattern settings" follows the pattern also on opening.
    assert FIELDS["EnvCreateMainChem"]["when"] == {"key": "EnvCreateType", "values": [1, 2]}
    assert FIELDS["SeasonRad"]["hide"] and FIELDS["Flow"]["when"]["key"] == "isDiffusion"
