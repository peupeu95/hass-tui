"""Mock minimal de l'API WebSocket Home Assistant, en loopback (127.0.0.1).

Sert uniquement aux tests : authentification par jeton, get_states, get_config,
subscribe_events (state_changed) et call_service pour les domaines usuels.
"""
from __future__ import annotations

import asyncio
import json

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed


class ServiceError(Exception):
    pass


def base_states() -> dict[str, dict]:
    def st(eid, state, **attrs):
        return {"entity_id": eid, "state": state, "attributes": {"friendly_name": attrs.pop("name"), **attrs}, "last_changed": "2024-01-01T00:00:00+00:00", "last_updated": "2024-01-01T00:00:00+00:00", "context": {}}

    return {
        "light.salon": st("light.salon", "on", name="Lumière salon", brightness=200, supported_color_modes=["brightness"]),
        "light.cuisine": st("light.cuisine", "off", name="Lumière cuisine"),
        "cover.volet_salon": st("cover.volet_salon", "open", name="Volet salon", current_position=100),
        "cover.volet_chambre": st("cover.volet_chambre", "closed", name="Volet chambre", current_position=0),
        "switch.prise_tv": st("switch.prise_tv", "on", name="Prise TV"),
        "fan.ventilateur": st("fan.ventilateur", "off", name="Ventilateur", percentage=50),
        "climate.chauffage": st("climate.chauffage", "heat", name="Chauffage", temperature=19.0, current_temperature=20.5, min_temp=7, max_temp=30, hvac_modes=["off", "heat", "cool"]),
        "media_player.tv": st("media_player.tv", "playing", name="TV salon", volume_level=0.4),
        "lock.porte_entree": st("lock.porte_entree", "locked", name="Porte d'entrée"),
        "vacuum.aspirateur": st("vacuum.aspirateur", "docked", name="Aspirateur"),
        "script.bonsoir": st("script.bonsoir", "off", name="Script bonsoir"),
        "update.home_assistant_core": st("update.home_assistant_core", "on", name="Home Assistant Core", installed_version="2024.1.0", latest_version="2024.2.0"),
        "update.addon_mosquitto": st("update.addon_mosquitto", "off", name="Mosquitto broker", installed_version="6.3.0", latest_version="6.4.0"),
        "sensor.temperature_salon": st("sensor.temperature_salon", "21.5", name="Température salon", unit_of_measurement="°C"),
        "binary_sensor.porte_ouverte": st("binary_sensor.porte_ouverte", "off", name="Porte ouverte"),
    }


class MockHA:
    def __init__(self, token: str = "test-token", port: int = 0):
        self.token = token
        self.states = base_states()
        self.subscribers: dict = {}  # ws -> set(subscription ids)
        self.server = None
        self.port = port

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    async def __aenter__(self) -> "MockHA":
        self.server = await serve(self._handler, "127.0.0.1", self.port)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *exc) -> None:
        self.server.close()
        await self.server.wait_closed()

    # ------------------------------------------------------------ protocol

    async def _send(self, ws, payload: dict) -> None:
        await ws.send(json.dumps(payload))

    async def _handler(self, ws) -> None:
        await self._send(ws, {"type": "auth_required", "ha_version": "2024.2.0"})
        authed = False
        self.subscribers[ws] = set()
        try:
            async for raw in ws:
                msg = json.loads(raw)
                kind = msg.get("type")
                if kind == "auth":
                    if msg.get("access_token") == self.token:
                        authed = True
                        await self._send(ws, {"type": "auth_ok", "ha_version": "2024.2.0"})
                    else:
                        await self._send(ws, {"type": "auth_invalid", "message": "Invalid access token"})
                    continue
                if not authed:
                    continue
                mid = msg.get("id")
                if kind == "get_states":
                    await self._send(ws, {"id": mid, "type": "result", "success": True,
                                          "result": [dict(s) for s in self.states.values()]})
                elif kind == "get_config":
                    await self._send(ws, {"id": mid, "type": "result", "success": True,
                                          "result": {"version": "2024.2.0", "location_name": "Maison Test",
                                                     "latitude": 48.85, "longitude": 2.35,
                                                     "components": ["light", "cover", "switch", "update"]}})
                elif kind == "subscribe_events":
                    self.subscribers[ws].add(mid)
                    await self._send(ws, {"id": mid, "type": "result", "success": True, "result": None})
                elif kind == "unsubscribe_events":
                    self.subscribers[ws].discard(mid)
                    await self._send(ws, {"id": mid, "type": "result", "success": True, "result": None})
                elif kind == "call_service":
                    try:
                        changed = self.apply_service(msg["domain"], msg["service"], msg.get("service_data") or {})
                    except ServiceError as exc:
                        await self._send(ws, {"id": mid, "type": "result", "success": False,
                                              "error": {"code": "service_not_found", "message": str(exc)}})
                    else:
                        await self._send(ws, {"id": mid, "type": "result", "success": True,
                                              "result": [dict(new) for _, _, new in changed]})
                        await self._broadcast(changed)
                else:
                    await self._send(ws, {"id": mid, "type": "result", "success": False,
                                          "error": {"code": "unknown_command", "message": f"commande inconnue: {kind}"}})
        except ConnectionClosed:
            pass
        finally:
            self.subscribers.pop(ws, None)

    async def _broadcast(self, changed: list) -> None:
        for ws, sub_ids in list(self.subscribers.items()):
            for sub_id in sub_ids:
                for eid, old, new in changed:
                    await ws.send(json.dumps({
                        "id": sub_id,
                        "type": "event",
                        "event": {
                            "event_type": "state_changed",
                            "data": {"entity_id": eid, "old_state": old, "new_state": new},
                            "origin": "LOCAL",
                            "time_fired": "2024-01-01T00:00:00+00:00",
                            "context": {},
                        },
                    }))

    async def push_state_change(self, entity_id: str, new_state: str, **attrs) -> None:
        """Simule un changement d'état externe (ex: quelqu'un éteint une lampe)."""
        st = self.states[entity_id]
        old = dict(st)
        st["state"] = new_state
        st["attributes"].update(attrs)
        await self._broadcast([(entity_id, old, dict(st))])

    # ------------------------------------------------------------ services

    def apply_service(self, domain: str, service: str, data: dict) -> list:
        eid = data.get("entity_id")
        if isinstance(eid, list):
            eid = eid[0] if eid else None
        st = self.states.get(eid) if eid else None
        if st is None:
            raise ServiceError(f"entité introuvable : {eid}")
        changed: list = []

        def set_state(new_state, **attrs):
            old = dict(st)
            st["state"] = new_state
            st["attributes"].update(attrs)
            changed.append((eid, old, dict(st)))

        def toggle():
            set_state("off" if st["state"] == "on" else "on")

        if domain == "homeassistant":
            if service == "turn_on":
                set_state("on")
            elif service == "turn_off":
                set_state("off")
            elif service == "toggle":
                toggle()
            else:
                raise ServiceError(f"service inconnu homeassistant.{service}")
        elif domain == "light":
            if service == "turn_on":
                attrs = {}
                if "brightness_pct" in data:
                    attrs["brightness"] = round(data["brightness_pct"] / 100 * 255)
                if "color_temp_kelvin" in data:
                    kelvin = int(data["color_temp_kelvin"])
                    attrs["color_temp_kelvin"] = kelvin
                    attrs["color_temp"] = round(1_000_000 / kelvin)  # mireds
                set_state("on", **attrs)
            elif service == "turn_off":
                set_state("off")
            elif service == "toggle":
                toggle()
            else:
                raise ServiceError(f"service inconnu light.{service}")
        elif domain == "cover":
            if service == "open_cover":
                set_state("open", current_position=100)
            elif service == "close_cover":
                set_state("closed", current_position=0)
            elif service == "stop_cover":
                pass
            elif service == "set_cover_position":
                pos = int(data.get("position", 0))
                set_state("open" if pos > 0 else "closed", current_position=pos)
            elif service == "toggle":
                if st["state"] == "open":
                    set_state("closed", current_position=0)
                else:
                    set_state("open", current_position=100)
            else:
                raise ServiceError(f"service inconnu cover.{service}")
        elif domain == "switch":
            if service == "turn_on":
                set_state("on")
            elif service == "turn_off":
                set_state("off")
            elif service == "toggle":
                toggle()
            else:
                raise ServiceError(f"service inconnu switch.{service}")
        elif domain == "fan":
            if service == "set_percentage":
                pct = float(data.get("percentage", 0))
                set_state("on" if pct > 0 else "off", percentage=pct)
            elif service == "turn_on":
                set_state("on")
            elif service == "turn_off":
                set_state("off")
            elif service == "toggle":
                toggle()
            else:
                raise ServiceError(f"service inconnu fan.{service}")
        elif domain == "climate":
            if service == "set_hvac_mode":
                set_state(data["hvac_mode"])
            elif service == "set_temperature":
                set_state(st["state"], temperature=float(data["temperature"]))
            elif service == "turn_off":
                set_state("off")
            elif service == "turn_on":
                set_state("heat")
            elif service == "toggle":
                set_state("heat" if st["state"] == "off" else "off")
            else:
                raise ServiceError(f"service inconnu climate.{service}")
        elif domain == "media_player":
            if service == "media_play":
                set_state("playing")
            elif service == "media_pause":
                set_state("paused")
            elif service == "media_play_pause":
                set_state("paused" if st["state"] == "playing" else "playing")
            elif service == "volume_set":
                set_state(st["state"], volume_level=float(data.get("volume_level", 0)))
            elif service == "turn_off":
                set_state("off")
            elif service == "turn_on":
                set_state("playing")
            elif service == "toggle":
                toggle()
            else:
                raise ServiceError(f"service inconnu media_player.{service}")
        elif domain == "lock":
            if service == "lock":
                set_state("locked")
            elif service == "unlock":
                set_state("unlocked")
            elif service == "toggle":
                set_state("unlocked" if st["state"] == "locked" else "locked")
            else:
                raise ServiceError(f"service inconnu lock.{service}")
        elif domain == "vacuum":
            if service == "start":
                set_state("cleaning")
            elif service == "pause":
                set_state("paused")
            elif service == "return_to_base":
                set_state("docked")
            else:
                raise ServiceError(f"service inconnu vacuum.{service}")
        elif domain == "update":
            if service == "install":
                set_state("off", installed_version=st["attributes"].get("latest_version"))
            elif service == "skip":
                set_state("off")
            else:
                raise ServiceError(f"service inconnu update.{service}")
        elif domain in ("script", "scene", "input_button", "input_boolean", "button"):
            if service == "turn_on":
                set_state("on")
            else:
                raise ServiceError(f"service inconnu {domain}.{service}")
        else:
            raise ServiceError(f"domaine inconnu {domain}")
        return changed
