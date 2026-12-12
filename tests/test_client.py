import asyncio

import pytest

from hass_tui.client import HAError, HomeAssistantClient


async def wait_for(predicate, timeout=5.0, interval=0.05):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return True
        await asyncio.sleep(interval)
    return False


async def test_connect_get_states_and_service(mock_ha):
    events = []
    client = HomeAssistantClient(
        mock_ha.url, "test-token",
        on_state_changed=events.append,
        reconnect_delay=0.1,
    )
    client.start()
    try:
        await asyncio.wait_for(client.wait_connected(), 5)
        states = await client.get_states()
        assert any(s["entity_id"] == "light.salon" for s in states)
        assert client.states["light.salon"]["state"] == "on"

        await client.call_service("homeassistant", "toggle", {"entity_id": "light.salon"})
        assert mock_ha.states["light.salon"]["state"] == "off"
        assert await wait_for(lambda: client.states["light.salon"]["state"] == "off")
        assert any(
            c.entity_id == "light.salon" and c.old_state["state"] == "on" and c.new_state["state"] == "off"
            for c in events
        )

        await client.call_service("cover", "set_cover_position", {"entity_id": "cover.volet_salon", "position": 30})
        assert mock_ha.states["cover.volet_salon"]["attributes"]["current_position"] == 30

        await client.call_service("light", "turn_on", {"entity_id": "light.salon", "color_temp_kelvin": 2700})
        assert mock_ha.states["light.salon"]["attributes"]["color_temp_kelvin"] == 2700
        assert mock_ha.states["light.salon"]["attributes"]["color_temp"] == 370  # mireds (1e6/2700)
    finally:
        await client.stop()


async def test_service_error_raises_haerror(mock_ha):
    client = HomeAssistantClient(mock_ha.url, "test-token", reconnect_delay=0.1)
    client.start()
    try:
        await asyncio.wait_for(client.wait_connected(), 5)
        with pytest.raises(HAError):
            await client.call_service("light", "service_inexistant", {"entity_id": "light.salon"})
        with pytest.raises(HAError):
            await client.call_service("light", "turn_on", {"entity_id": "light.inconnue"})
    finally:
        await client.stop()


async def test_auth_invalid_stops_client(mock_ha):
    disconnected = []
    client = HomeAssistantClient(
        mock_ha.url, "mauvais-jeton",
        on_disconnected=disconnected.append,
        reconnect_delay=0.1,
    )
    client.start()
    try:
        assert await wait_for(lambda: any("authentification" in r for r in disconnected), timeout=5)
        assert not client.connected.is_set()
    finally:
        await client.stop()


async def test_reconnect_after_drop(mock_ha):
    connected = []
    client = HomeAssistantClient(
        mock_ha.url, "test-token",
        on_connected=lambda cfg: connected.append(cfg),
        reconnect_delay=0.1,
    )
    client.start()
    try:
        await asyncio.wait_for(client.wait_connected(), 5)
        assert await wait_for(lambda: len(connected) >= 1)
        await client.reconnect()
        assert await wait_for(lambda: len(connected) >= 2, timeout=5)
        states = await client.get_states()
        assert len(states) >= 10
    finally:
        await client.stop()


async def test_call_service_while_disconnected_raises(mock_ha):
    client = HomeAssistantClient(mock_ha.url, "test-token", reconnect_delay=0.1)
    with pytest.raises(HAError, match="non connecté"):
        await client.call_service("light", "turn_on", {"entity_id": "light.salon"})
