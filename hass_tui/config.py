"""Chargement de la configuration (TOML, variables d'environnement, CLI)."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path


class ConfigError(Exception):
    """Configuration manquante ou invalide."""


TEMPLATE = """# Configuration de hass-tui
# URL de ton instance Home Assistant :
url = "http://homeassistant.local:8123"
# Jeton d'accès longue durée : dans HA, clique sur ton nom (en bas à gauche)
# -> "Jetons d'accès longue durée" -> "Créer un jeton".
token = "COLLEZ_VOTRE_JETON_ICI"

# Notifications quand un item passe à l'un de ces états :
notify_state_changes = true
notify_on_states = ["on", "off", "unavailable"]
# Restreindre aux domaines de ton choix (liste vide = tous les domaines) :
notify_domains = []

# Taille du journal d'événements affiché avec la touche "e" :
event_log_size = 200
# Délai (secondes) entre deux tentatives de reconnexion :
reconnect_delay = 5.0
# Afficher aussi les items "passifs" (capteurs, météo, personnes...) :
show_passive = false

# Graphiques (touche "g") : patterns glob des capteurs numériques à tracer.
# Ajuste selon tes capteurs réels (voir HA : Outils de développement -> États) :
graph_cpu_pattern = "sensor.docker_*cpu"
graph_ram_pattern = "sensor.docker_*ram"
graph_history_size = 240      # points conservés par capteur
graph_refresh = 5.0           # secondes entre deux rafraîchissements des graphiques
"""


def default_config_path() -> Path:
    env = os.environ.get("HASS_TUI_CONFIG")
    if env:
        return Path(env)
    xdg = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(xdg) / "hass-tui" / "config.toml"


@dataclass
class Config:
    url: str
    token: str
    notify_state_changes: bool = True
    notify_on_states: tuple[str, ...] = ("on", "off", "unavailable")
    notify_domains: tuple[str, ...] = ()
    event_log_size: int = 200
    reconnect_delay: float = 5.0
    show_passive: bool = False
    graph_cpu_pattern: str = "sensor.docker_*cpu"
    graph_ram_pattern: str = "sensor.docker_*ram"
    graph_history_size: int = 240
    graph_refresh: float = 5.0

    @property
    def ws_url(self) -> str:
        base = self.url.rstrip("/")
        if base.startswith("https://"):
            return "wss://" + base[len("https://"):] + "/api/websocket"
        if base.startswith("http://"):
            return "ws://" + base[len("http://"):] + "/api/websocket"
        return "ws://" + base + "/api/websocket"


def normalize_url(url: str) -> str:
    url = url.strip().rstrip("/")
    if "://" not in url:
        url = "http://" + url
    return url


def load_config(path: str | os.PathLike | None = None,
                url: str | None = None,
                token: str | None = None) -> Config:
    """Charge la config : fichier TOML, puis env HASS_URL / HASS_TOKEN, puis args CLI."""
    config_path = Path(path) if path else default_config_path()
    data: dict = {}
    if config_path.exists():
        with config_path.open("rb") as handle:
            data = tomllib.load(handle)
    url = url or os.environ.get("HASS_URL") or data.get("url")
    token = token or os.environ.get("HASS_TOKEN") or data.get("token")
    if not url:
        raise ConfigError(
            "URL de Home Assistant introuvable. "
            "Renseigne `url` dans la config, la variable HASS_URL, ou l'option --url."
        )
    if not token or token == "COLLEZ_VOTRE_JETON_ICI":
        raise ConfigError(
            "Jeton d'accès introuvable. Crée un jeton longue durée dans Home Assistant "
            "(profil -> jetons d'accès longue durée), puis renseigne `token` dans la config, "
            "la variable HASS_TOKEN, ou l'option --token."
        )
    return Config(
        url=normalize_url(str(url)),
        token=str(token),
        notify_state_changes=bool(data.get("notify_state_changes", True)),
        notify_on_states=tuple(data.get("notify_on_states", ("on", "off", "unavailable"))),
        notify_domains=tuple(data.get("notify_domains", ())),
        event_log_size=int(data.get("event_log_size", 200)),
        reconnect_delay=float(data.get("reconnect_delay", 5.0)),
        show_passive=bool(data.get("show_passive", False)),
        graph_cpu_pattern=str(data.get("graph_cpu_pattern", "sensor.docker_*cpu")),
        graph_ram_pattern=str(data.get("graph_ram_pattern", "sensor.docker_*ram")),
        graph_history_size=int(data.get("graph_history_size", 240)),
        graph_refresh=float(data.get("graph_refresh", 5.0)),
    )


def write_template(path: str | os.PathLike | None = None) -> Path:
    config_path = Path(path) if path else default_config_path()
    if config_path.exists():
        raise ConfigError(f"{config_path} existe déjà — je ne l'écrase pas.")
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(TEMPLATE, encoding="utf-8")
    return config_path
