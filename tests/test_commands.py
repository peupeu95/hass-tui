import pytest

from hass_tui.commands import CommandError, parse_command, resolve_command, resolve_entity_id, suggestions
from tests.mock_ha import base_states

STATES = base_states()


def test_parse():
    parsed = parse_command("toggle light.salon")
    assert parsed.verb == "toggle"
    assert parsed.args == ["light.salon"]
    with pytest.raises(CommandError):
        parse_command("   ")


def test_resolve_toggle():
    domain, service, eid, data = resolve_command(parse_command("toggle light.salon"), STATES)
    assert (domain, service, eid) == ("homeassistant", "toggle", "light.salon")
    assert data == {}


def test_resolve_open_close_stop():
    assert resolve_command(parse_command("open volet_salon"), STATES)[1] == "open_cover"
    assert resolve_command(parse_command("close volet_chambre"), STATES)[1] == "close_cover"
    assert resolve_command(parse_command("stop cover.volet_salon"), STATES)[1] == "stop_cover"


def test_resolve_partial_name():
    _, _, eid, _ = resolve_command(parse_command("off cuisine"), STATES)
    assert eid == "light.cuisine"


def test_resolve_unknown_entity():
    with pytest.raises(CommandError, match="inconnue|correspond"):
        resolve_command(parse_command("toggle rien_du_tout"), STATES)


def test_resolve_ambiguous():
    with pytest.raises(CommandError, match="ambigu"):
        resolve_command(parse_command("toggle volet"), STATES)


def test_set_light_brightness():
    domain, service, eid, data = resolve_command(parse_command("set salon 60"), STATES)
    assert (domain, service, eid) == ("light", "turn_on", "light.salon")
    assert data == {"brightness_pct": 60.0}


def test_set_light_kelvin_keyword():
    domain, service, eid, data = resolve_command(parse_command("set salon kelvin 2700"), STATES)
    assert (domain, service, eid) == ("light", "turn_on", "light.salon")
    assert data == {"color_temp_kelvin": 2700}


def test_set_light_kelvin_suffix_k():
    _, _, _, data = resolve_command(parse_command("set light.salon 4000k"), STATES)
    assert data == {"color_temp_kelvin": 4000}


def test_set_light_kelvin_invalid():
    with pytest.raises(CommandError, match="température invalide"):
        resolve_command(parse_command("set light.salon kelvin abc"), STATES)
    with pytest.raises(CommandError, match="hors plage"):
        resolve_command(parse_command("set light.salon kelvin 99999"), STATES)


def test_set_cover_position():
    _, service, eid, data = resolve_command(parse_command("set cover.volet_salon 30"), STATES)
    assert service == "set_cover_position"
    assert data == {"position": 30.0}


def test_set_media_volume_converts_to_ratio():
    _, service, _, data = resolve_command(parse_command("set tv 25"), STATES)
    assert service == "volume_set"
    assert data == {"volume_level": 0.25}


def test_set_unsupported_domain():
    with pytest.raises(CommandError, match="non supporté"):
        resolve_command(parse_command("set sensor.temperature_salon 20"), STATES)


def test_set_bad_value():
    with pytest.raises(CommandError, match="valeur invalide"):
        resolve_command(parse_command("set light.salon abc"), STATES)


def test_unknown_verb():
    with pytest.raises(CommandError, match="verbe inconnu"):
        resolve_command(parse_command("frobnicate light.salon"), STATES)


def test_suggestions_verbs():
    assert suggestions("tog", STATES) == "toggle"
    assert suggestions("up", STATES) == "updates"
    assert suggestions("zzz", STATES) is None


def test_suggestions_entities():
    assert suggestions("toggle li", STATES) == "toggle light.cuisine" or suggestions("toggle li", STATES) == "toggle light.salon"
    assert suggestions("open volet_", STATES) in ("open volet_chambre", "open volet_salon") or suggestions("open volet_", STATES).startswith("open cover.volet")
    assert suggestions("set ", STATES) is None or suggestions("set ", STATES).startswith("set ")


def test_resolve_entity_id_exact_and_fuzzy():
    assert resolve_entity_id("light.salon", STATES) == "light.salon"
    assert resolve_entity_id("salon", STATES) == "light.salon"
    with pytest.raises(CommandError):
        resolve_entity_id("nope.nope", STATES)
