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
    # the form shows the defaults as set_default_params sets them; their values change
    # often and are not pinned here (user decision, 2026-10-17)
    envp = envp_defaults()
    P = envp[0]
    v = read_settings(envp)
    for key in ("StartCO", "BIOBirthEnergy", "BIOTempPenalty", "Temp_Down", "BIOMoveEn",
                "BIOMoveEnForMass", "BIOVirusVictimLifeDec"):
        assert v[key] == P[key], key
    assert v["Diff"] == pytest.approx(float(P["Diff"]))
    assert v["isDiffusion"] is bool(P["isDiffusion"]) and v["DiffON_2"] is bool(P["DiffON"][2])
    assert v["Gravity"] is bool(P["Gravity"] > 0) and v["DNAFoodTypeOn_3"] is bool(P["DNAFoodTypeOn"][3])


def test_move_price_per_mass_is_a_setting():
    f = FIELDS["BIOMoveEnForMass"]
    assert (f["type"], f["min"], f["max"]) == ("range", 0, 5)
    envp = envp_defaults()
    apply_settings(envp, validate({"BIOMoveEnForMass": 4}))
    assert envp[0]["BIOMoveEnForMass"] == 4
    with pytest.raises(ValueError):
        validate({"BIOMoveEnForMass": 6})


def test_predator_energy_is_gone():
    # BIOEX: predators get a share of the victim's Energy since 0.3.11, and self-eating
    # a fixed amount (user decision, 2026-10-16)
    assert "BIOEX" not in FIELDS and "BIOEX" not in ENVP_DTYPE.names
    with pytest.raises(ValueError):
        validate({"BIOEX": 25})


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
    assert list(P["DNAFoodTypeOn"]) == [1, 1, 1, 0, 0, 1, 0] + [1] * 6
    P["Gravity"] = 45           # an existing strength is kept while the box stays checked
    apply_settings(envp, {})
    assert P["Gravity"] == 45
    apply_settings(envp, {"Gravity": False})
    assert P["Gravity"] == 0


def test_messages_switch_is_off_by_default_and_in_random_worlds():
    # user decision, 2026-10-26
    from lifegenes.environment import RandomParams
    envp = envp_defaults()
    assert read_settings(envp)["NoMessages"] is False
    apply_settings(envp, validate({"NoMessages": True}))
    assert envp[0]["NoMessages"]
    RandomParams(envp)
    assert not envp[0]["NoMessages"]


def test_restart_after_is_off_by_default_and_random_worlds_keep_it():
    # user decision, 2026-10-27
    from lifegenes.environment import RandomParams
    envp = envp_defaults()
    assert read_settings(envp)["RestartAfter"] == 0
    assert [o["value"] for o in FIELDS["RestartAfter"]["options"]] == [0, 100_000, 500_000, 1_000_000]
    apply_settings(envp, validate({"RestartAfter": 500_000}))
    RandomParams(envp)
    assert envp[0]["RestartAfter"] == 500_000
    with pytest.raises(ValueError):
        validate({"RestartAfter": 1234})


def test_omnivores_switch_sets_all_six():
    # food 7..12 (user decision, 2026-10-17)
    envp = envp_defaults()
    assert read_settings(envp)["DNAFoodTypeOn_7"] is True
    apply_settings(envp, validate({"DNAFoodTypeOn_7": False}))
    assert list(envp[0]["DNAFoodTypeOn"]) == [1] * 7 + [0] * 6
    assert read_settings(envp)["DNAFoodTypeOn_7"] is False


def test_enabled_by_other_fields():
    # Delphi bug #31 (fixed): Dispersion follows "Random filling", not its visibility.
    assert FIELDS["BIODevMax"]["when"] == {"key": "isDev", "values": [True]}
    # Delphi bug #32 (fixed): "Pattern settings" follows the pattern also on opening.
    assert FIELDS["EnvCreateMainChem"]["when"] == {"key": "EnvCreateType", "values": [1, 2]}
    assert FIELDS["SeasonRad"]["hide"] and FIELDS["Flow"]["when"]["key"] == "isDiffusion"
