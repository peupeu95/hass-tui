"""Client WebSocket pour l'API Home Assistant (/api/websocket).

Gère l'authentification par jeton, la souscription aux événements
`state_changed`, les appels de services et la reconnexion automatique.
"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any, Callable

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

log = logging.getLogger("hass_tui.client")


class HAError(Exception):
    """Erreur renvoyée par l'API Home Assistant (ou de connexion)."""

    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.code = code


@dataclass
class StateChange:
    entity_id: str
    old_state: dict | None
    new_state: dict | None


class HomeAssistantClient:
    def __init__(
        self,
        url: str,
        token: str,
        *,
        on_states: Callable[[list[dict]], None] | None = None,
        on_state_changed: Callable[[StateChange], None] | None = None,
        on_connected: Callable[[dict], None] | None = None,
        on_disconnected: Callable[[str], None] | None = None,
        reconnect_delay: float = 5.0,
    ):
        base = url.rstrip("/")
        if base.startswith("https://"):
            ws_base = "wss://" + base[len("https://"):]
        elif base.startswith("http://"):
            ws_base = "ws://" + base[len("http://"):]
        else:
            ws_base = "ws://" + base
        self.ws_url = ws_base + "/api/websocket"
        self.token = token
        self.on_states = on_states
        self.on_state_changed = on_state_changed
        self.on_connected = on_connected
        self.on_disconnected = on_disconnected
        self.reconnect_delay = reconnect_delay

        self.connected = asyncio.Event()
        self.states: dict[str, dict] = {}
        self.config: dict[str, Any] = {}

        self._pending: dict[int, asyncio.Future] = {}
        self._next_id = 0
        self._ws: Any = None
        self._send_lock = asyncio.Lock()
        self._stop = False
        self._task: asyncio.Task | None = None

    # ------------------------------------------------------------------ API

    def start(self) -> None:
        """Démarre la boucle de connexion (tâche de fond, avec reconnexion)."""
        if self._task is None or self._task.done():
            self._stop = False
            self._task = asyncio.create_task(self._run(), name="hass-ws")

    async def stop(self) -> None:
        self._stop = True
        ws, self._ws = self._ws, None
        if ws is not None:
            try:
                await ws.close()
            except Exception:
                pass
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(HAError("client arrêté"))
        self._pending.clear()
        self.connected.clear()

    async def wait_connected(self, timeout: float | None = None) -> None:
        await asyncio.wait_for(asyncio.shield(self.connected.wait()), timeout)

    async def reconnect(self) -> None:
        """Force la reconnexion (la boucle de fond se reconnecte toute seule)."""
        ws, self._ws = self._ws, None
        if ws is not None:
            try:
                await ws.close()
            except Exception:
                pass

    async def get_states(self) -> list[dict]:
        result = await self._command({"type": "get_states"})
        self.states = {s["entity_id"]: s for s in result}
        return result

    async def call_service(self, domain: str, service: str, service_data: dict | None = None) -> Any:
        return await self._command({
            "type": "call_service",
            "domain": domain,
            "service": service,
            "service_data": service_data or {},
        })

    # ------------------------------------------------------------- interne

    async def _command(self, payload: dict) -> Any:
        if self._ws is None or not self.connected.is_set():
            raise HAError("non connecté à Home Assistant")
        self._next_id += 1
        payload = {**payload, "id": self._next_id}
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pending[self._next_id] = fut
        try:
            await self._send(payload)
        except Exception:
            self._pending.pop(self._next_id, None)
            raise
        return await fut

    async def _send(self, payload: dict) -> None:
        ws = self._ws
        if ws is None:
            raise HAError("non connecté à Home Assistant")
        async with self._send_lock:
            await ws.send(json.dumps(payload))

    async def _run(self) -> None:
        while not self._stop:
            try:
                async with connect(self.ws_url, ping_interval=20, ping_timeout=20, close_timeout=5) as ws:
                    self._ws = ws
                    self.connected.clear()
                    await self._send({"type": "auth", "access_token": self.token})
                    bootstrap = asyncio.create_task(self._bootstrap())
                    try:
                        async for raw in ws:
                            self._handle_message(raw)
                    finally:
                        bootstrap.cancel()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # ConnectionClosed, OSError, TimeoutError...
                if not self._stop:
                    log.warning("connexion perdue (%s), reconnexion dans %.1fs", exc, self.reconnect_delay)
            finally:
                self._ws = None
                self.connected.clear()
                if not self._stop and self.on_disconnected:
                    try:
                        self.on_disconnected("connexion perdue")
                    except Exception:
                        log.exception("callback on_disconnected")
            if self._stop:
                break
            await asyncio.sleep(self.reconnect_delay)

    async def _bootstrap(self) -> None:
        """Après auth_ok : souscrit aux événements puis charge les états."""
        await self.connected.wait()
        await self._command({"type": "subscribe_events", "event_type": "state_changed"})
        try:
            self.config = await self._command({"type": "get_config"}) or {}
        except HAError:
            self.config = {}
        states = await self.get_states()
        if self.on_states:
            self.on_states(list(states))
        if self.on_connected:
            self.on_connected(self.config)

    def _handle_message(self, raw: str | bytes) -> None:
        msg = json.loads(raw)
        kind = msg.get("type")
        if kind == "auth_required":
            asyncio.ensure_future(self._send({"type": "auth", "access_token": self.token}))
        elif kind == "auth_ok":
            self.connected.set()
        elif kind == "auth_invalid":
            reason = f"authentification refusée : {msg.get('message', 'jeton invalide')}"
            log.error(reason)
            if self.on_disconnected:
                self.on_disconnected(reason)
            self._stop = True  # inutile de réessayer avec un mauvais jeton
            if self._ws is not None:
                asyncio.ensure_future(self._ws.close())
        elif kind == "result":
            fut = self._pending.pop(msg.get("id"), None)
            if fut is not None and not fut.done():
                if msg.get("success"):
                    fut.set_result(msg.get("result"))
                else:
                    error = msg.get("error", {})
                    fut.set_exception(HAError(error.get("message", "erreur Home Assistant"), error.get("code")))
        elif kind == "event":
            event = msg.get("event", {})
            if event.get("event_type") == "state_changed":
                data = event.get("data", {})
                entity_id = data.get("entity_id")
                old = data.get("old_state")
                new = data.get("new_state")
                if entity_id is None:
                    return
                if new is not None:
                    self.states[entity_id] = new
                else:
                    self.states.pop(entity_id, None)
                if self.on_state_changed:
                    self.on_state_changed(StateChange(entity_id, old, new))
