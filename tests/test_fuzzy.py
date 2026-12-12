from hass_tui.fuzzy import fuzzy_match, fuzzy_score


def test_empty_query_matches_everything():
    assert fuzzy_score("", "light.salon") == 0.0


def test_substring_scores_better_than_scattered():
    assert fuzzy_score("salon", "light.salon") is not None
    assert fuzzy_score("salon", "light.salon") > fuzzy_score("salon", "sensor.salon_x")
    assert fuzzy_score("salon", "salon") > fuzzy_score("salon", "x_salon")


def test_subsequence_match():
    assert fuzzy_score("lsalon", "light.salon") is not None
    assert fuzzy_score("lsn", "light.salon") is not None


def test_no_match_returns_none():
    assert fuzzy_score("xyz", "light.salon") is None
    assert fuzzy_score("zzz", "") is None


def test_accents_are_ignored():
    assert fuzzy_score("lumiere", "Lumière salon") is not None
    assert fuzzy_score("volet chambre", "Volet chambre") is not None


def test_case_insensitive():
    assert fuzzy_score("SALON", "light.salon") is not None


def test_fuzzy_match_orders_results():
    candidates = ["light.cuisine", "light.salon", "cover.volet_salon", "sensor.salon_temperature"]
    result = fuzzy_match("salon", candidates)
    assert result[0] in ("light.salon", "cover.volet_salon", "sensor.salon_temperature")
    assert "light.cuisine" not in result
    assert set(result) == {"light.salon", "cover.volet_salon", "sensor.salon_temperature"}
