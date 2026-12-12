"""Petites aides sur les états Home Assistant (domaines, icônes, noms)."""
from __future__ import annotations

DOMAIN_ICONS = {
    "light": "💡",
    "cover": "🪟",
    "switch": "🔌",
    "fan": "🌀",
    "climate": "🌡️",
    "lock": "🔒",
    "media_player": "🔊",
    "vacuum": "🤖",
    "sensor": "📈",
    "binary_sensor": "🚪",
    "sun": "☀️",
    "weather": "🌦️",
    "input_boolean": "☑️",
    "input_button": "🔘",
    "script": "📜",
    "scene": "🎬",
    "button": "🔳",
    "person": "🧑",
    "device_tracker": "📍",
    "camera": "📷",
    "alarm_control_panel": "🚨",
    "update": "⬆️",
    "automation": "⚙️",
    "notify": "🔔",
}

# Domaines sans action utile au quotidien : masqués par défaut (touche "a" pour tout afficher).
PASSIVE_DOMAINS = {
    "sensor", "binary_sensor", "sun", "weather", "zone", "person",
    "device_tracker", "calendar", "event", "todo", "schedule", "update",
    "image", "camera", "number", "text", "time", "date", "datetime",
    "input_number", "input_text", "input_datetime",
}

STATE_STYLES = {
    "on": "bold green",
    "open": "bold green",
    "unlocked": "bold green",
    "playing": "bold green",
    "cleaning": "bold green",
    "heat": "bold dark_orange",
    "cool": "bold cyan",
    "off": "grey62",
    "closed": "grey62",
    "locked": "bold yellow",
    "paused": "yellow",
    "idle": "yellow",
    "docked": "yellow",
    "unavailable": "bold red",
    "unknown": "bold red",
}


def domain_of(entity_id: str) -> str:
    return entity_id.split(".", 1)[0]


def friendly_name(state: dict) -> str:
    return state.get("attributes", {}).get("friendly_name") or state.get("entity_id", "?")


def icon_for(entity_id: str) -> str:
    return DOMAIN_ICONS.get(domain_of(entity_id), "🏠")


def state_style(state: str | None) -> str:
    if not state:
        return "bold red"
    return STATE_STYLES.get(state, "white")
