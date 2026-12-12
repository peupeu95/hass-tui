"""Point d'entrée CLI : `hass-tui` ou `python -m hass_tui`."""
from __future__ import annotations

import argparse
import sys

from .config import ConfigError, default_config_path, load_config, write_template


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hass-tui",
        description="Client TUI Home Assistant pour le quotidien : lumières, stores, "
                    "notifications d'état et mises à jour.",
    )
    parser.add_argument("--config", help="chemin du fichier de configuration TOML")
    parser.add_argument("--url", help="URL de Home Assistant (ex: http://homeassistant.local:8123)")
    parser.add_argument("--token", help="jeton d'accès longue durée Home Assistant")
    parser.add_argument(
        "command", nargs="?", choices=["init"],
        help="`init` : créer un fichier de configuration modèle",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "init":
        try:
            path = write_template(args.config)
        except ConfigError as exc:
            print(f"❌ {exc}", file=sys.stderr)
            return 2
        print(f"✅ Modèle de configuration écrit dans {path}")
        print("   Édite-le (url + token), puis lance simplement : hass-tui")
        return 0
    try:
        config = load_config(args.config, args.url, args.token)
    except ConfigError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        print(
            f"\nCrée la config avec : hass-tui init   (fichier par défaut : {default_config_path()})"
            "\nOu définis les variables d'environnement HASS_URL et HASS_TOKEN.",
            file=sys.stderr,
        )
        return 2
    from .app import HassApp

    HassApp(config).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
