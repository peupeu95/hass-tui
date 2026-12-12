"""Actions disponibles selon le domaine d'une entité (lumière, store, etc.)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .entities import PASSIVE_DOMAINS, domain_of


@dataclass
class Param:
    """Paramètre numérique réglable (luminosité, position, volume...)."""
    key: str                       # clé dans service_data (ex: brightness_pct)
    label: str
    minimum: float
    maximum: float
    step: float
    service: str                   # service appelé quand on change la valeur
    domain: str | None = None      # None = domaine de l'entité
    convert: Callable[[float], float] = lambda v: v
    current: Callable[[dict], float] = lambda entity: 0.0


@dataclass
class Action:
    """Une action déclenchée par un bouton."""
    label: str
    service: str
    domain: str | None = None      # None = domaine de l'entité
    data: dict = field(default_factory=dict)
    param: Param | None = None     # si renseigné, l'action est un réglage numérique


def _brightness_pct(entity: dict) -> float:
    brightness = entity.get("attributes", {}).get("brightness")
    if brightness is None:
        return 100.0
    return round(brightness / 255 * 100)


def actions_for(entity: dict) -> list[Action]:
    """Liste des actions pertinentes pour l'état `entity` donné."""
    entity_id = entity["entity_id"]
    domain = domain_of(entity_id)
    attrs = entity.get("attributes", {})
    if domain in PASSIVE_DOMAINS:
        return []

    actions: list[Action] = []
    if domain == "light":
        actions += [
            Action("🔀 Basculer", "toggle"),
            Action("✨ Allumer", "turn_on"),
            Action("🌑 Éteindre", "turn_off"),
            Action("", "turn_on", param=Param(
                key="brightness_pct", label="Luminosité %", minimum=1, maximum=100, step=5,
                service="turn_on", current=_brightness_pct,
            )),
        ]
    elif domain == "cover":
        actions += [
            Action("⬆️ Ouvrir", "open_cover"),
            Action("⏹️ Arrêter", "stop_cover"),
            Action("⬇️ Fermer", "close_cover"),
            Action("", "set_cover_position", param=Param(
                key="position", label="Position %", minimum=0, maximum=100, step=5,
                service="set_cover_position",
                current=lambda e: float(e.get("attributes", {}).get("current_position", 0)),
            )),
        ]
    elif domain == "switch":
        actions.append(Action("🔀 Basculer", "toggle"))
    elif domain == "fan":
        actions += [
            Action("🔀 Basculer", "toggle"),
            Action("", "set_percentage", param=Param(
                key="percentage", label="Vitesse %", minimum=0, maximum=100, step=5,
                service="set_percentage",
                current=lambda e: float(e.get("attributes", {}).get("percentage", 0) or 0),
            )),
        ]
    elif domain == "climate":
        actions.append(Action("🔀 Basculer", "toggle"))
        modes = [m for m in attrs.get("hvac_modes", ["heat", "cool", "off"]) if m]
        if modes:
            current_mode = entity.get("state")
            nxt = modes[(modes.index(current_mode) + 1) % len(modes)] if current_mode in modes else modes[0]
            actions.append(Action(f"🌡️ Mode → {nxt}", "set_hvac_mode", data={"hvac_mode": nxt}))
        if attrs.get("temperature") is not None:
            actions.append(Action("", "set_temperature", param=Param(
                key="temperature", label="Température °C",
                minimum=float(attrs.get("min_temp", 5)), maximum=float(attrs.get("max_temp", 35)),
                step=0.5, service="set_temperature",
                convert=lambda v: round(v, 1),
                current=lambda e: float(e.get("attributes", {}).get("temperature", 20)),
            )))
    elif domain == "lock":
        actions += [Action("🔒 Verrouiller", "lock"), Action("🔓 Déverrouiller", "unlock")]
    elif domain == "media_player":
        actions += [
            Action("⏯️ Lecture/Pause", "media_play_pause"),
            Action("▶️ Lecture", "media_play"),
            Action("⏸️ Pause", "media_pause"),
            Action("", "volume_set", param=Param(
                key="volume_level", label="Volume %", minimum=0, maximum=100, step=2,
                service="volume_set", convert=lambda v: round(v / 100, 2),
                current=lambda e: round(float(e.get("attributes", {}).get("volume_level", 0) or 0) * 100),
            )),
        ]
    elif domain == "vacuum":
        actions += [
            Action("▶️ Démarrer", "start"),
            Action("⏸️ Pause", "pause"),
            Action("🏠 Retour à la base", "return_to_base"),
        ]
    elif domain in ("input_boolean", "input_button", "script", "scene", "button"):
        actions.append(Action("▶️ Activer", "turn_on"))
    else:
        actions.append(Action("🔀 Basculer", "toggle", domain="homeassistant"))
    return actions
