"""Graphiques ASCII (sparklines) pour capteurs numériques (CPU, RAM, ...).

L'historique se construit en direct depuis les événements `state_changed`
(plus l'état initial au chargement) — pas besoin de l'enregistreur HA.
Les capteurs affichés sont sélectionnés par des patterns glob, ex.
`sensor.docker_*cpu` / `sensor.docker_*ram` (config `graph_cpu_pattern` /
`graph_ram_pattern`).
"""
from __future__ import annotations

import fnmatch
import time
from collections import deque
from dataclasses import dataclass, field

from rich.text import Text

BLOCKS = "▁▂▃▄▅▆▇█"
PALETTE = ["green", "cyan", "magenta", "yellow", "blue", "red", "bright_green", "bright_cyan"]


@dataclass
class History:
    """Historique temporel des valeurs numériques, par entité."""

    size: int = 240
    series: dict[str, deque] = field(default_factory=dict)  # eid -> deque[(t, value)]

    def push(self, entity_id: str, value: float, t: float | None = None) -> None:
        dq = self.series.setdefault(entity_id, deque(maxlen=self.size))
        dq.append((t if t is not None else time.time(), value))

    def values(self, entity_id: str) -> list[float]:
        return [v for _, v in self.series.get(entity_id, ())]


def parse_value(state: str | None) -> float | None:
    """Convertit un état HA en float, ou None si non numérique."""
    if state is None or state in ("", "unknown", "unavailable"):
        return None
    try:
        return float(state)
    except (TypeError, ValueError):
        return None


def match_sensors(pattern: str, states: dict) -> list[str]:
    """Entity IDs correspondant au glob `pattern` (ex: sensor.docker_*cpu)."""
    return sorted(eid for eid in states if fnmatch.fnmatchcase(eid, pattern))


def sparkline(values: list[float], width: int = 60) -> str:
    """Sparkline en blocs ▁▂▃▄▅▆▇█, rééchantillonnée à `width` caractères."""
    if not values:
        return ""
    if len(values) > width:
        step = len(values) / width
        values = [values[min(len(values) - 1, int(i * step))] for i in range(width)]
    lo, hi = min(values), max(values)
    span = hi - lo
    if span == 0:
        return BLOCKS[3] * len(values)
    return "".join(BLOCKS[min(7, int((v - lo) / span * 7.999))] for v in values)


def render_chart(title: str, series: dict[str, list[float]], width: int = 60, max_series: int = 8) -> Text:
    """Rendu : une ligne par capteur (entity_id + sparkline colorée + min/max/actuel)."""
    text = Text()
    text.append(title + "\n", style="bold")
    items = list(series.items())[:max_series]
    if not items:
        text.append("(aucun capteur ne correspond au pattern)\n", style="dim")
    for i, (eid, values) in enumerate(items):
        color = PALETTE[i % len(PALETTE)]
        text.append(f"{eid} ", style=color)
        text.append(sparkline(values, width), style=color)
        if values:
            text.append(f"   min {min(values):.0f} · max {max(values):.0f} · actuel {values[-1]:.1f}\n", style="dim")
        else:
            text.append("\n")
    if len(series) > max_series:
        text.append(f"… et {len(series) - max_series} capteur(s) de plus\n", style="dim")
    return text
