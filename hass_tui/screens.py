"""Écrans modaux : recherche floue d'entité, mises à jour, aide."""
from __future__ import annotations

import asyncio

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Input, Label, OptionList, SelectionList, Static

from .entities import domain_of, friendly_name, icon_for, state_style
from .fuzzy import fuzzy_score
from .graphs import match_sensors, render_chart


class EntityPicker(ModalScreen[str | None]):
    """Recherche floue d'une entité (ouverte avec Ctrl+P ou la palette)."""

    CSS = """
    EntityPicker {
        align: center middle;
    }
    #picker {
        width: 70;
        height: 24;
        border: solid $primary;
        background: $surface;
        padding: 1;
    }
    #picker_list {
        height: 1fr;
    }
    """

    BINDINGS = [("escape", "cancel", "Annuler")]

    def __init__(self, title: str = "Rechercher une entité…") -> None:
        super().__init__()
        self._title = title

    def compose(self) -> ComposeResult:
        with Vertical(id="picker"):
            yield Label(self._title, id="picker_title")
            yield Input(placeholder="nom ou entity_id (recherche floue)…", id="picker_input")
            yield SelectionList(id="picker_list")

    def on_mount(self) -> None:
        self.query_one("#picker_input", Input).focus()
        self.refresh_results("")

    def _candidates(self) -> list[tuple[str, str]]:
        app = self.app
        states = getattr(app, "states", {})
        return [(eid, friendly_name(st)) for eid, st in states.items()]

    def refresh_results(self, query: str) -> None:
        selection = self.query_one("#picker_list", SelectionList)
        selection.clear_options()
        scored: list[tuple[float, str, str]] = []
        for eid, name in self._candidates():
            score_id = fuzzy_score(query, eid)
            score_name = fuzzy_score(query, name)
            scores = [s for s in (score_id, score_name) if s is not None]
            if not scores:
                continue
            best = max(scores)
            if score_name is not None:
                best += 5.0  # le nom est plus parlant que l'entity_id
            scored.append((-best, eid, name))
        scored.sort()
        for _, eid, name in scored[:50]:
            state = getattr(self.app, "states", {}).get(eid, {}).get("state", "?")
            selection.add_option((f"{icon_for(eid)} {name}  [{state}]  ({eid})", eid))
        if scored:
            selection.highlighted = 0

    @on(Input.Changed, "#picker_input")
    def _on_query_changed(self, event: Input.Changed) -> None:
        self.refresh_results(event.value)

    @on(Input.Submitted, "#picker_input")
    def _on_query_submitted(self, event: Input.Submitted) -> None:
        selection = self.query_one("#picker_list", SelectionList)
        highlighted = selection.highlighted_option
        if highlighted is not None:
            self.dismiss(highlighted.value)
        elif selection.options:
            self.dismiss(selection.options[0].value)
        else:
            self.dismiss(None)

    @on(OptionList.OptionSelected, "#picker_list")
    def _on_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option.value)

    def action_cancel(self) -> None:
        self.dismiss(None)


class UpdatesScreen(ModalScreen[None]):
    """Liste des mises à jour disponibles, avec installation / ignorance."""

    CSS = """
    UpdatesScreen {
        align: center middle;
    }
    #updates {
        width: 80;
        height: 22;
        border: solid $primary;
        background: $surface;
        padding: 1;
    }
    #updates_table {
        height: 1fr;
    }
    #updates_buttons {
        height: auto;
    }
    #updates_buttons Button {
        margin-right: 1;
    }
    """

    BINDINGS = [("escape", "dismiss", "Fermer"), ("q", "dismiss", "Fermer"), ("a", "toggle_all", "Toutes/dispo")]

    def compose(self) -> ComposeResult:
        with Vertical(id="updates"):
            yield Label("⬆️ Mises à jour Home Assistant", id="updates_title")
            yield DataTable(id="updates_table", cursor_type="row")
            with Horizontal(id="updates_buttons"):
                yield Button("Installer", id="btn_install", variant="primary")
                yield Button("Ignorer", id="btn_skip")
                yield Button("Tout afficher", id="btn_all")
                yield Button("Rafraîchir", id="btn_refresh")
                yield Button("Fermer", id="btn_close")

    def on_mount(self) -> None:
        self._current: str | None = None
        self._show_all = False  # par défaut : seules les mises à jour disponibles (state == "on")
        table = self.query_one("#updates_table", DataTable)
        table.add_columns("Nom", "Entity ID", "Installée", "Disponible", "État")
        self.refresh_table()

    def update_entities(self) -> list[tuple[str, dict]]:
        """Entités update affichées : seulement celles en attente (state == "on"),
        ou toutes si _show_all est activé (bouton « Tout afficher » / touche a)."""
        app = self.app
        states = getattr(app, "states", {})
        return sorted(
            ((eid, st) for eid, st in states.items()
             if domain_of(eid) == "update" and (self._show_all or st.get("state") == "on")),
            key=lambda item: (item[1].get("state") != "on", friendly_name(item[1]).casefold()),
        )

    def action_toggle_all(self) -> None:
        self._show_all = not getattr(self, "_show_all", False)
        self.refresh_table()

    def refresh_table(self) -> None:
        table = self.query_one("#updates_table", DataTable)
        table.clear(columns=True)
        table.add_columns("Nom", "Entity ID", "Installée", "Disponible", "État")
        entities = self.update_entities()
        for eid, st in entities:
            attrs = st.get("attributes", {})
            state = st.get("state", "?")
            table.add_row(
                f"{icon_for(eid)} {friendly_name(st)}",
                eid,
                str(attrs.get("installed_version", "?")),
                str(attrs.get("latest_version", "?")),
                state,
                key=eid,
            )
        if self._current not in {eid for eid, _ in entities}:
            self._current = None
        states = getattr(self.app, "states", {})
        all_updates = [(eid, st) for eid, st in states.items() if domain_of(eid) == "update"]
        pending = sum(1 for _, st in all_updates if st.get("state") == "on")
        title = self.query_one("#updates_title", Label)
        if self._show_all:
            title.update(f"⬆️ Mises à jour : {pending} disponible(s) sur {len(all_updates)}")
        elif pending:
            title.update(f"⬆️ {pending} mise(s) à jour disponible(s)")
        else:
            title.update("⬆️ Aucune mise à jour disponible 🎉")
        self.query_one("#btn_all", Button).label = "Dispo seulement" if self._show_all else "Tout afficher"

    @on(DataTable.RowHighlighted, "#updates_table")
    def _on_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        self._current = str(event.row_key.value)

    async def install_selected(self) -> None:
        if not self._current:
            self.app.notify("Sélectionne d'abord une mise à jour dans la liste.", severity="warning")
            return
        await self.app.do_service("update", "install", self._current)
        await self._sync()

    async def skip_selected(self) -> None:
        if not self._current:
            self.app.notify("Sélectionne d'abord une mise à jour dans la liste.", severity="warning")
            return
        await self.app.do_service("update", "skip", self._current)
        await self._sync()

    async def _sync(self) -> None:
        await self.app.refresh_states()
        self.refresh_table()
        await asyncio.sleep(0.2)
        self.refresh_table()

    @on(Button.Pressed, "#btn_install")
    async def _install(self, event: Button.Pressed) -> None:
        await self.install_selected()

    @on(Button.Pressed, "#btn_skip")
    async def _skip(self, event: Button.Pressed) -> None:
        await self.skip_selected()

    @on(Button.Pressed, "#btn_all")
    def _toggle_all(self, event: Button.Pressed) -> None:
        self.action_toggle_all()

    @on(Button.Pressed, "#btn_refresh")
    async def _refresh(self, event: Button.Pressed) -> None:
        await self._sync()

    @on(Button.Pressed, "#btn_close")
    def _close(self, event: Button.Pressed) -> None:
        self.dismiss(None)


class GraphsScreen(ModalScreen[None]):
    """Graphiques CPU / RAM (sparklines) basés sur des patterns de capteurs
    (config : graph_cpu_pattern / graph_ram_pattern, ex. sensor.docker_*cpu)."""

    CSS = """
    GraphsScreen {
        align: center middle;
    }
    #graphs {
        width: 92;
        height: auto;
        max-height: 92%;
        border: solid $primary;
        background: $surface;
        padding: 1 2;
        overflow-y: auto;
    }
    #graphs_buttons {
        height: auto;
    }
    #graphs_buttons Button {
        margin-right: 1;
    }
    """

    BINDINGS = [("escape", "dismiss", "Fermer"), ("q", "dismiss", "Fermer"), ("g", "dismiss", "Fermer")]

    def compose(self) -> ComposeResult:
        with Vertical(id="graphs"):
            yield Label("📈 Graphiques", id="graphs_title")
            yield Static("", id="graph_cpu")
            yield Static("", id="graph_ram")
            with Horizontal(id="graphs_buttons"):
                yield Button("Rafraîchir", id="btn_graph_refresh")
                yield Button("Fermer", id="btn_graph_close")

    def on_mount(self) -> None:
        self.refresh_graphs()
        cfg = self.app.config
        self.set_interval(max(1.0, cfg.graph_refresh), self.refresh_graphs)

    def refresh_graphs(self) -> None:
        app = self.app
        states = getattr(app, "states", {})
        cfg = app.config
        width = 60
        cpu = match_sensors(cfg.graph_cpu_pattern, states)
        ram = match_sensors(cfg.graph_ram_pattern, states)
        self.query_one("#graph_cpu", Static).update(
            render_chart(f"CPU  ({cfg.graph_cpu_pattern})", {e: app.history.values(e) for e in cpu}, width)
        )
        self.query_one("#graph_ram", Static).update(
            render_chart(f"RAM  ({cfg.graph_ram_pattern})", {e: app.history.values(e) for e in ram}, width)
        )

    @on(Button.Pressed, "#btn_graph_refresh")
    def _refresh(self, event: Button.Pressed) -> None:
        self.refresh_graphs()

    @on(Button.Pressed, "#btn_graph_close")
    def _close(self, event: Button.Pressed) -> None:
        self.dismiss(None)


class HelpScreen(ModalScreen[None]):
    """Aide / raccourcis."""

    CSS = """
    HelpScreen {
        align: center middle;
    }
    #help {
        width: 78;
        height: auto;
        max-height: 90%;
        border: solid $primary;
        background: $surface;
        padding: 1 2;
    }
    """

    BINDINGS = [("escape", "dismiss", "Fermer"), ("q", "dismiss", "Fermer"), ("?", "dismiss", "Fermer")]

    TEXT = """[bold]hass-tui — raccourcis[/bold]

  ↑/↓, j/k    naviguer dans la liste des items
  Entrée       sélectionner l'item (détail + actions à droite)
  /            rechercher (filtre flou en direct, autocomplétion)
  :            ligne de commande
  Ctrl+P       palette de commandes (recherche floue d'item inclus)
  t            basculer l'item sélectionné (on/off)
  u            mises à jour (dispo seulement ; 'a' = tout afficher, Installer = la sélection)
  g            graphiques CPU/RAM (patterns : graph_cpu_pattern / graph_ram_pattern)
  e            afficher/masquer le journal des changements d'état
  a            afficher aussi les items passifs (capteurs, météo...)
  r            forcer la reconnexion
  q            quitter

[bold]Ligne de commande ( : )[/bold]

  toggle light.salon        on/off/open/close/stop/play/pause/lock/unlock/start...
  set cover.volet 50        luminosité (light), position (cover), volume (media_player),
                            température (climate), vitesse % (fan)
  set light.salon kelvin 2700  # température de couleur (Kelvin) — aussi : set light.salon 2700k
  updates · events · all · reconnect · help · quit

Les notifications apparaissent en haut à droite quand un item passe
à on / off / unavailable, et quand une mise à jour est disponible."""

    def compose(self) -> ComposeResult:
        with Vertical(id="help"):
            yield Static(self.TEXT, markup=True)

    def action_dismiss(self) -> None:
        self.dismiss(None)
