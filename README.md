# hass-tui

Client **TUI** (terminal) pour Home Assistant, pensé pour le **daily run** :
allumer/éteindre les lumières, manipuler les stores, et être notifié des
changements d'état et des mises à jour. Pas d'automations, pas de dashboards.

- Liste des items avec **recherche floue** (insensible à la casse et aux accents :
  `lumiere` trouve « Lumière salon ») et **autocomplétion** (Tab) des noms d'items.
- Panneau d'actions contextuelles selon le domaine : lumière (on/off/luminosité),
  store (ouvrir/arrêter/fermer/position), switch, ventilateur, climatisation
  (mode, température), serrure, média (lecture/pause/volume), aspirateur, scripts…
- Ligne de commande intégrée (`:`) : `toggle light.salon`, `set cover.volet 50`,
  `open volet_chambre`, `updates`, … avec autocomplétion des verbes et des items.
- Palette de commandes **Ctrl+P** (recherche floue d'item incluse).
- **Notifications** (toast en haut à droite) quand n'importe quel item passe à
  `on` / `off` / `unavailable`, et quand une **mise à jour est disponible**.
- Écran **mises à jour** (`u`) : n'affiche **par défaut que les mises à jour
  disponibles** (bouton « Tout afficher » / touche `a` pour voir aussi celles à jour),
  lancer l'installation (`update.install`) ou ignorer — sur la ligne sélectionnée.
- **Journal des événements** (`e`) : historique des changements d'état reçus en
  temps réel via WebSocket.
- **Graphiques CPU/RAM** (`g`) : sparklines ASCII alimentées en direct par les
  `state_changed`, pour des patterns de capteurs configurables
  (`graph_cpu_pattern = "sensor.docker_*cpu"`, `graph_ram_pattern = "sensor.docker_*ram"`).
- Reconnexion automatique avec délai configurable.

## Installation

```bash
pip install -e /chemin/vers/hass-tui        # ou : pip install hass-tui (si publié)
```

Dépendances : Python ≥ 3.11, `textual`, `websockets`.

## Configuration

```bash
hass-tui init        # crée ~/.config/hass-tui/config.toml
```

Puis édite le fichier :

```toml
url = "http://homeassistant.local:8123"
token = "JETON_ACCES_LONGUE_DUREE"
notify_state_changes = true
notify_on_states = ["on", "off", "unavailable"]
notify_domains = []        # vide = tous les domaines
```

Le jeton se crée dans Home Assistant : ton profil (en bas à gauche) →
« Jetons d'accès longue durée » → « Créer un jeton ».

Tu peux aussi passer par les variables d'environnement `HASS_URL` / `HASS_TOKEN`,
ou les options `--url` / `--token` (qui priment sur tout le reste).

## Lancement

```bash
hass-tui
```

## Raccourcis

| Touche | Action |
|---|---|
| `↑`/`↓` (ou `j`/`k`) | naviguer dans la liste |
| `Entrée` | sélectionner l'item (détail + actions à droite) |
| `/` | recherche floue en direct + autocomplétion |
| `:` | ligne de commande |
| `Ctrl+P` | palette de commandes |
| `t` | basculer l'item sélectionné |
| `u` | mises à jour (voir + installer) |
| `g` | graphiques CPU/RAM (patterns `sensor.docker_*cpu` / `sensor.docker_*ram`) |
| `e` | afficher/masquer le journal d'événements |
| `a` | afficher aussi les items passifs (capteurs, météo, personnes…) |
| `r` | forcer la reconnexion |
| `?` | aide |
| `q` | quitter |

## Ligne de commande

```
toggle light.salon          # aussi : on, off, open, close, stop, play, pause, lock, unlock, start, dock
set light.salon 60           # luminosité % (light), position (cover), volume % (media_player),
                             # température (climate), vitesse % (fan)
set light.salon kelvin 2700   # température de couleur en Kelvin (aussi : set light.salon 2700k)
set cover.volet 30
updates · events · graphs · all · reconnect · help · quit
```

Les noms partiels fonctionnent : `toggle salon` trouve `light.salon` (s'il est unique).

## Tests

```bash
pip install -e ".[dev]"
pytest
```

Les tests utilisent un **mock de l'API WebSocket Home Assistant en loopback**
(`tests/mock_ha.py`) : aucune instance réelle ni aucun accès réseau externe.
Les tests TUI tournent en headless via `App.run_test()` (Pilot Textual).

## Architecture

```
hass_tui/
├── cli.py       # point d'entrée (argparse, init, lancement)
├── config.py    # TOML + env + CLI, validation
├── client.py    # client WebSocket HA : auth, get_states, call_service,
│                # subscribe_events(state_changed), reconnexion auto
├── fuzzy.py     # matching flou (sous-séquence, accents, débuts de mots)
├── entities.py  # icônes, domaines passifs, styles d'état
├── actions.py   # actions/paramètres par domaine (light, cover, climate, …)
├── commands.py  # parsing de la ligne de commande + autocomplétion
├── screens.py   # écrans modaux : recherche floue, mises à jour, aide
└── app.py       # l'app Textual (liste, détails, actions, notifications, journal)
```
