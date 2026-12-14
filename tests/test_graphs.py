import asyncio

from textual.widgets import Static

from hass_tui.app import HassApp
from hass_tui.graphs import History, match_sensors, parse_value, render_chart, sparkline
from hass_tui.screens import GraphsScreen
from tests.conftest import make_config


async def wait_for(predicate, timeout=5.0, interval=0.05):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return True
        await asyncio.sleep(interval)
    return False


def test_parse_value():
    assert parse_value("12.5") == 12.5
    assert parse_value("-3") == -3.0
    assert parse_value("unknown") is None
    assert parse_value("unavailable") is None
    assert parse_value("") is None
    assert parse_value(None) is None
    assert parse_value("on") is None


def test_match_sensors_glob():
    states = {
        "sensor.docker_ha_cpu": {},
        "sensor.docker_db_cpu": {},
        "sensor.docker_ha_ram": {},
        "light.salon": {},
    }
    assert match_sensors("sensor.docker_*cpu", states) == ["sensor.docker_db_cpu", "sensor.docker_ha_cpu"]
    assert match_sensors("sensor.docker_*ram", states) == ["sensor.docker_ha_ram"]
    assert match_sensors("sensor.*", states) == [
        "sensor.docker_db_cpu", "sensor.docker_ha_cpu", "sensor.docker_ha_ram",
    ]
    assert match_sensors("sensor.none*", states) == []


def test_history_maxlen_and_sparkline():
    h = History(size=5)
    for v in [1, 2, 3, 4, 5, 6]:
        h.push("sensor.x", float(v), t=float(v))
    assert h.values("sensor.x") == [2.0, 3.0, 4.0, 5.0, 6.0]  # maxlen
    s = sparkline([0, 5, 10], width=10)
    assert len(s) == 3 and s[0] == "▁" and s[-1] == "█"
    assert sparkline([], 10) == ""
    flat = sparkline([7, 7, 7], width=5)
    assert len(flat) == 3 and flat == "▄▄▄"
    wide = sparkline(list(range(100)), width=20)
    assert len(wide) == 20
    chart = render_chart("CPU", {"sensor.docker_ha_cpu": [1.0, 9.0, 5.0]}, width=10)
    assert "sensor.docker_ha_cpu" in str(chart) and "actuel" in str(chart)


async def test_graphs_screen_docker_sensors(mock_ha):
    mock_ha.states["sensor.docker_ha_cpu"] = {
        "entity_id": "sensor.docker_ha_cpu", "state": "12.0",
        "attributes": {"friendly_name": "Docker HA CPU", "unit_of_measurement": "%"},
        "last_changed": "", "last_updated": "", "context": {},
    }
    mock_ha.states["sensor.docker_ha_ram"] = {
        "entity_id": "sensor.docker_ha_ram", "state": "512",
        "attributes": {"friendly_name": "Docker HA RAM", "unit_of_measurement": "MB"},
        "last_changed": "", "last_updated": "", "context": {},
    }
    app = HassApp(make_config(mock_ha))
    async with app.run_test(size=(120, 40)) as pilot:
        await asyncio.wait_for(app._loaded.wait(), 5)
        await pilot.pause()
        # l'état initial a nourri l'historique
        assert app.history.values("sensor.docker_ha_cpu") == [12.0]
        # un changement d'état en direct nourrit aussi l'historique
        await mock_ha.push_state_change("sensor.docker_ha_cpu", "55.5")
        assert await wait_for(lambda: app.history.values("sensor.docker_ha_cpu")[-1] == 55.5)

        app.action_graphs()
        await pilot.pause()
        assert isinstance(app.screen, GraphsScreen)
        cpu = str(app.screen.query_one("#graph_cpu", Static).render())
        ram = str(app.screen.query_one("#graph_ram", Static).render())
        assert "sensor.docker_ha_cpu" in cpu and "55.5" in cpu
        assert "sensor.docker_ha_ram" in ram and "512" in ram
        assert "light.salon" not in cpu  # pattern non correspondant exclu
        app.pop_screen()
