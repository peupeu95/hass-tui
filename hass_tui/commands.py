"""Ligne de commande intégrée : `toggle light.salon`, `set cover.volet 50`, `updates`..."""
from __future__ import annotations

from dataclasses import dataclass

from .entities import domain_of
from .fuzzy import fuzzy_match


class CommandError(Exception):
    pass


META_VERBS = {
    "updates", "miseajour", "maj",
    "events", "journal",
    "help", "aide",
    "quit", "quitter", "exit",
    "reconnect", "reconnecter",
    "all", "tout",
    "ls", "liste",
    "graphs", "graphique", "graphiques",
}

VERB_SERVICES = {
    "on": ("homeassistant", "turn_on"),
    "off": ("homeassistant", "turn_off"),
    "toggle": ("homeassistant", "toggle"),
    "open": ("cover", "open_cover"),
    "close": ("cover", "close_cover"),
    "stop": ("cover", "stop_cover"),
    "press": ("homeassistant", "turn_on"),
    "play": ("media_player", "media_play"),
    "pause": ("media_player", "media_pause"),
    "playpause": ("media_player", "media_play_pause"),
    "lock": ("lock", "lock"),
    "unlock": ("lock", "unlock"),
    "start": ("vacuum", "start"),
    "dock": ("vacuum", "return_to_base"),
    "home": ("vacuum", "return_to_base"),
}

SET_MAP = {
    "light": ("light", "turn_on", lambda v: {"brightness_pct": v}),
    "cover": ("cover", "set_cover_position", lambda v: {"position": v}),
    "fan": ("fan", "set_percentage", lambda v: {"percentage": v}),
    "climate": ("climate", "set_temperature", lambda v: {"temperature": v}),
    "media_player": ("media_player", "volume_set", lambda v: {"volume_level": round(v / 100, 4)}),
    "number": ("number", "set_value", lambda v: {"value": v}),
    "input_number": ("input_number", "set_value", lambda v: {"value": v}),
}


@dataclass
class ParsedCommand:
    verb: str
    args: list[str]


def parse_command(line: str) -> ParsedCommand:
    parts = line.split()
    if not parts:
        raise CommandError("commande vide")
    return ParsedCommand(verb=parts[0].casefold(), args=parts[1:])


def resolve_entity_id(arg: str, states: dict[str, dict]) -> str:
    """Résout un nom partiel en entity_id (ex: `salon` -> `light.salon`)."""
    if arg in states:
        return arg
    if "." in arg:
        matches = fuzzy_match(arg, list(states))
        if matches:
            raise CommandError(f"{arg} introuvable — voulait dire {matches[0]} ?")
        raise CommandError(f"entité inconnue : {arg}")
    prefix = [eid for eid in states if eid.split(".", 1)[1].startswith(arg.casefold())]
    if len(prefix) == 1:
        return prefix[0]
    if len(prefix) > 1:
        raise CommandError(f"`{arg}` est ambigu : {', '.join(sorted(prefix)[:8])}")
    matches = fuzzy_match(arg, list(states))
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise CommandError(f"`{arg}` ne correspond à rien — proches : {', '.join(matches[:5])}")
    raise CommandError(f"entité inconnue : {arg}")


def resolve_command(parsed: ParsedCommand, states: dict[str, dict]) -> tuple[str, str, str, dict]:
    """Transforme une commande parsée en (domain, service, entity_id, service_data)."""
    verb = parsed.verb
    if verb in META_VERBS:
        raise CommandError("commande interne, pas un service")
    if verb == "set":
        if len(parsed.args) < 2:
            raise CommandError("usage : set <entité> <valeur>   ex: set light.salon 60   |   set light.salon kelvin 2700")
        eid = resolve_entity_id(parsed.args[0], states)
        domain = domain_of(eid)
        # set light.x kelvin 2700  /  set light.x 2700k  -> température de couleur (Kelvin)
        if domain == "light":
            raw = parsed.args[1]
            kelvin_arg = None
            if len(parsed.args) >= 3 and raw.casefold() in ("kelvin", "k"):
                kelvin_arg = parsed.args[2]
            elif raw.casefold().endswith("k"):
                kelvin_arg = raw[:-1]
            if kelvin_arg is not None:
                try:
                    kelvin = float(kelvin_arg.replace(",", "."))
                except ValueError:
                    raise CommandError(f"température invalide : {kelvin_arg!r} (kelvin attendu, ex: 2700)")
                if not (1000 <= kelvin <= 10000):
                    raise CommandError(f"kelvin hors plage : {kelvin:g} (attendu environ 2000–6500)")
                return "light", "turn_on", eid, {"color_temp_kelvin": int(round(kelvin))}
        try:
            value = float(parsed.args[1].replace(",", "."))
        except ValueError:
            raise CommandError(f"valeur invalide : {parsed.args[1]!r} (nombre attendu)")
        if domain not in SET_MAP:
            raise CommandError(f"`set` non supporté pour le domaine `{domain}`")
        svc_domain, service, make_data = SET_MAP[domain]
        return svc_domain, service, eid, make_data(value)
    if verb not in VERB_SERVICES:
        raise CommandError(
            f"verbe inconnu : {verb!r} — verbes : {', '.join(sorted(VERB_SERVICES))}, set, "
            + ", ".join(sorted(META_VERBS))
        )
    if not parsed.args:
        raise CommandError(f"usage : {verb} <entité>")
    eid = resolve_entity_id(parsed.args[0], states)
    domain, service = VERB_SERVICES[verb]
    return domain, service, eid, {}


def suggestions(line: str, states: dict[str, dict]) -> str | None:
    """Autocomplétion pour la ligne de commande : verbes puis entity_id."""
    if not line:
        return None
    ends_with_space = line.endswith(" ")
    parts = line.split(" ")
    if len(parts) == 1 and not ends_with_space:
        needle = parts[0].casefold()
        for verb in sorted(VERB_SERVICES) + sorted(META_VERBS) + ["set"]:
            if verb.startswith(needle) and verb != needle:
                return verb
        return None
    verb = parts[0].casefold()
    if verb not in VERB_SERVICES and verb != "set":
        return None
    rest = "" if ends_with_space else parts[-1]
    prefix = line[: len(line) - len(rest)]
    needle = rest.casefold()
    for eid in sorted(states):
        if eid.casefold().startswith(needle) and eid.casefold() != needle:
            return prefix + eid
    matches = fuzzy_match(rest, list(states))
    if matches:
        return prefix + matches[0]
    return None
