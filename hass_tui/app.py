"""Application TUI hass-tui (Textual)."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime

from rich.table import Table
from rich.text import Text
from textual import on
from textual.app import App, ComposeResult, SystemCommand
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.suggester import Suggester
from textual.widget import Widget
from textual.widgets import Button, DataTable, Footer, Header, Input, Label, RichLog, Static

from .actions import Action, Param, actions_for
from .client import HAError, HomeAssistantClient, StateChange
from .commands import CommandError, META_VERBS, parse_command, resolve_command, suggestions
from .config import Config
from .entities import PASSIVE_DOMAINS, domain_of, friendly_name, icon_for, state_style
from .fuzzy import fuzzy_score
from .graphs import History, parse_value
from .screens import EntityPicker, GraphsScreen, HelpScreen, UpdatesScreen


class StatesLoaded(Message):
    def __init__(self, states: list[dict]) -> None:
        super().__init__()
        self.states = states


class StateChangedMsg(Message):
    def __init__(self, change: StateChange) -> None:
        super().__init__()
        self.change = change


class ConnectedMsg(Message):
    def __init__(self, config: dict) -> None:
        super().__init__()
        self.config = config


class DisconnectedMsg(Message):
    def __init__(self, reason: str) -> None:
        super().__init__()
        self.reason = reason


class EntitySuggester(Suggester):
    """Autocomplétion du champ de recherche avec les entity_id / noms connus."""

    def __init__(self, app: "HassApp") -> None:
        super().__init__(case_sensitive=True, use_cache=False)
        self._app = app

    async def get_suggestion(self, value: str) -> str | None:
        if not value:
            return None
        needle = value.casefold()
        for eid, st in self._app.states.items():
            if eid.casefold().startswith(needle) and eid.casefold() != needle:
                return eid
            name = friendly_name(st)
            if name.casefold().startswith(needle) and name.casefold() != needle:
                return name
        return None


class CommandSuggester(Suggester):
    """Autocomplétion de la ligne de commande (verbes puis entités)."""

    def __init__(self, app: "HassApp") -> None:
        super().__init__(case_sensitive=True, use_cache=False)
        self._app = app

    async def get_suggestion(self, value: str) -> str | None:
        return suggestions(value, self._app.states)


class HassApp(App[None]):
    TITLE = "hass-tui"

    CSS = """
    #update_banner {
        width: 100%;
        height: 1;
        border: none;
        background: $warning;
        color: $text;
        padding: 0 1;
        display: none;
    }
    #main { height: 1fr; }
    #sidebar {
        width: 50;
        border-right: solid $primary-background;
    }
    #search { margin: 0 1; }
    #entities { height: 1fr; padding: 0 1; }
    #detail { width: 1fr; padding: 0 1; }
    #entity_title { padding-top: 1; height: auto; text-style: bold; }
    #entity_state { height: auto; }
    #attributes {
        height: auto;
        max-height: 12;
        overflow-y: auto;
        border: solid $primary-background;
        padding: 0 1;
        margin: 0 1;
    }
    #actions_label { margin-top: 1; height: auto; text-style: bold; }
    #actions {
        height: auto;
        max-height: 14;
        overflow-y: auto;
        padding: 0 1;
    }
    #actions Button { margin: 0 0 1 0; width: 100%; }
    #params { height: auto; max-height: 10; overflow-y: auto; padding: 0 1 1 1; }
    .param-row { width: 100%; height: auto; }
    .param-row Label { width: 20; padding-top: 1; }
    .param-row Input { width: 10; }
    .param-row Button { min-width: 4; }
    #events_panel {
        height: 12;
        border-top: solid $primary-background;
        display: none;
        padding: 0 1;
    }
    #event_log { height: 1fr; }
    #command { border-top: solid $primary-background; }
    """

    BINDINGS = [
        Binding("q", "quit", "Quitter"),
        Binding("/", "focus_search", "Rechercher"),
        Binding(":", "focus_command", "Commande"),
        Binding("ctrl+p", "command_palette", "Palette"),
        Binding("u", "updates", "Mises à jour"),
        Binding("e", "toggle_events", "Journal"),
        Binding("t", "toggle_selected", "Basculer"),
        Binding("a", "toggle_passive", "Tous les items"),
        Binding("r", "reconnect", "Reconnecter"),
        Binding("g", "graphs", "Graphiques"),
        Binding("?", "help", "Aide"),
        Binding("escape", "focus_table", show=False),
    ]

    def __init__(self, config: Config) -> None:
        super().__init__()
        self.config = config
        self.states: dict[str, dict] = {}
        self.selected: str | None = None
        self.show_passive = config.show_passive
        self.query = ""
        self._loaded = asyncio.Event()
        self._update_notified: set[tuple[str, str]] = set()
        self._widget_seq = 0
        self.history = History(size=config.graph_history_size)
        self.client = HomeAssistantClient(
            config.url,
            config.token,
            on_states=lambda states: self.post_message(StatesLoaded(states)),
            on_state_changed=lambda change: self.post_message(StateChangedMsg(change)),
            on_connected=lambda cfg: self.post_message(ConnectedMsg(cfg)),
            on_disconnected=lambda reason: self.post_message(DisconnectedMsg(reason)),
            reconnect_delay=config.reconnect_delay,
        )

    # ------------------------------------------------------------- layout

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Button("⬆️ mises à jour…", id="update_banner")
        with Horizontal(id="main"):
            with Vertical(id="sidebar"):
                yield Input(placeholder="Rechercher…  ( / )", id="search")
                yield DataTable(id="entities", cursor_type="row", zebra_stripes=True)
            with Vertical(id="detail"):
                yield Static("Aucune sélection", id="entity_title")
                yield Static("", id="entity_state")
                yield Static("", id="attributes")
                yield Label("Actions", id="actions_label")
                yield Vertical(id="actions")
                yield Vertical(id="params")
        with Vertical(id="events_panel"):
            yield Label("Journal des changements d'état ( e pour masquer )", id="events_label")
            yield RichLog(id="event_log", wrap=True)
        yield Input(
            placeholder="Commande : toggle light.salon · set cover.volet 50 · updates …  ( : )",
            id="command",
        )
        yield Footer()

    def on_mount(self) -> None:
        self.sub_title = "connexion à Home Assistant…"
        table = self.query_one("#entities", DataTable)
        table.add_columns("Item", "État", "entity_id")
        self.query_one("#search", Input).suggester = EntitySuggester(self)
        self.query_one("#command", Input).suggester = CommandSuggester(self)
        self.query_one("#event_log", RichLog).max_lines = self.config.event_log_size
        self.client.start()

    # ------------------------------------------------------- client events

    def on_states_loaded(self, msg: StatesLoaded) -> None:
        self.states = {s["entity_id"]: s for s in msg.states}
        self._loaded.set()
        for eid, st in self.states.items():
            v = parse_value(st.get("state"))
            if v is not None:
                self.history.push(eid, v)
        self.refresh_entity_table()
        self.check_updates(notify=True)
        if self.selected is None:
            visible = self.visible_entities()
            if visible:
                self.select_entity(visible[0][0])

    def on_state_changed_msg(self, msg: StateChangedMsg) -> None:
        self.handle_state_change(msg.change)

    def on_connected_msg(self, msg: ConnectedMsg) -> None:
        cfg = msg.config or {}
        location = cfg.get("location_name", "")
        version = cfg.get("version", "")
        self.sub_title = f"● {location} · Home Assistant {version}".strip(" ·")

    def on_disconnected_msg(self, msg: DisconnectedMsg) -> None:
        self.sub_title = f"○ déconnecté ({msg.reason}) — reconnexion…"

    def handle_state_change(self, change: StateChange) -> None:
        eid = change.entity_id
        if change.new_state is not None:
            self.states[eid] = change.new_state
            v = parse_value(change.new_state.get("state"))
            if v is not None:
                self.history.push(eid, v)
        else:
            self.states.pop(eid, None)
        old = change.old_state.get("state") if change.old_state else None
        new = change.new_state.get("state") if change.new_state else None
        domain = domain_of(eid)
        if old != new:
            self.log_event(eid, old, new)
            if domain == "update":
                self.handle_update_change(eid, old, new, change.new_state)
            elif (
                self.config.notify_state_changes
                and new in self.config.notify_on_states
                and (not self.config.notify_domains or domain in self.config.notify_domains)
            ):
                name = friendly_name(change.new_state or change.old_state or {"entity_id": eid, "attributes": {}})
                self.notify(
                    f"{icon_for(eid)} {name} : {old or '∅'} → {new}",
                    title="Home Assistant",
                    timeout=6,
                )
        self.refresh_entity_table()
        if self.selected == eid:
            self.show_details()
        self.check_updates(notify=True)

    # ------------------------------------------------------------ updates

    def pending_updates(self) -> dict[str, dict]:
        return {
            eid: st for eid, st in self.states.items()
            if domain_of(eid) == "update" and st.get("state") == "on"
        }

    def check_updates(self, notify: bool = False) -> None:
        pending = self.pending_updates()
        banner = self.query_one("#update_banner", Button)
        if pending:
            banner.label = f"🔔 {len(pending)} mise(s) à jour disponible(s) — touche u pour installer"
            banner.display = True
            if notify:
                for eid, st in pending.items():
                    key = (eid, "on")
                    if key not in self._update_notified:
                        self._update_notified.add(key)
                        attrs = st.get("attributes", {})
                        self.notify(
                            f"{friendly_name(st)} : {attrs.get('installed_version', '?')} → "
                            f"{attrs.get('latest_version', '?')}",
                            title="⬆️ Mise à jour disponible",
                            severity="warning",
                            timeout=10,
                        )
        else:
            banner.display = False

    def handle_update_change(self, eid: str, old: str | None, new: str | None, state: dict | None) -> None:
        if new == "on" and old != "on":
            key = (eid, "on")
            if key not in self._update_notified:
                self._update_notified.add(key)
                attrs = (state or {}).get("attributes", {})
                self.notify(
                    f"{friendly_name(state or {'entity_id': eid, 'attributes': {}})} : "
                    f"{attrs.get('installed_version', '?')} → {attrs.get('latest_version', '?')}",
                    title="⬆️ Mise à jour disponible",
                    severity="warning",
                    timeout=10,
                )
        elif new == "off" and old == "on":
            self._update_notified.discard((eid, "on"))
            name = friendly_name(state or {"entity_id": eid, "attributes": {}})
            self.notify(f"✅ {name} : mise à jour installée", title="Mise à jour", timeout=8)

    async def refresh_states(self) -> None:
        states = await self.client.get_states()
        self.post_message(StatesLoaded(states))

    # --------------------------------------------------------- entity list

    def visible_entities(self) -> list[tuple[str, dict]]:
        items: list[tuple[str, dict]] = []
        query = self.query.strip()
        for eid, st in self.states.items():
            if not self.show_passive and domain_of(eid) in PASSIVE_DOMAINS:
                continue
            items.append((eid, st))
        if query:
            scored: list[tuple[float, int, tuple[str, dict]]] = []
            for index, (eid, st) in enumerate(items):
                score_id = fuzzy_score(query, eid)
                score_name = fuzzy_score(query, friendly_name(st))
                scores = [s for s in (score_id, score_name) if s is not None]
                if not scores:
                    continue
                best = max(scores)
                if score_name is not None:
                    best += 5.0
                scored.append((-best, index, (eid, st)))
            scored.sort(key=lambda entry: (entry[0], entry[1]))
            return [item for _, _, item in scored]
        items.sort(key=lambda item: (domain_of(item[0]), friendly_name(item[1]).casefold()))
        return items

    def refresh_entity_table(self) -> None:
        table = self.query_one("#entities", DataTable)
        visible = self.visible_entities()
        table.clear(columns=True)
        table.add_columns("Item", "État", "entity_id")
        for eid, st in visible:
            state = st.get("state", "?")
            name = friendly_name(st)
            item_text = Text(f"{icon_for(eid)} {name}")
            if state == "on":
                item_text.stylize("bold")
            table.add_row(item_text, Text(state, style=state_style(state)), Text(eid, style="dim"), key=eid)
        if self.selected in self.states:
            keys = [eid for eid, _ in visible]
            if self.selected in keys:
                table.move_cursor(row=keys.index(self.selected), animate=False)

    @on(DataTable.RowHighlighted, "#entities")
    def _on_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        self.select_entity(str(event.row_key.value))

    def select_entity(self, entity_id: str) -> None:
        self.selected = entity_id
        self.show_details()

    # ------------------------------------------------------------- details

    def show_details(self) -> None:
        st = self.states.get(self.selected or "")
        actions_box = self.query_one("#actions", Vertical)
        params_box = self.query_one("#params", Vertical)
        actions_box.remove_children()
        params_box.remove_children()
        if not st:
            self.query_one("#entity_title", Static).update("Aucune sélection")
            self.query_one("#entity_state", Static).update("")
            self.query_one("#attributes", Static).update("")
            return
        eid = st["entity_id"]
        attrs = st.get("attributes", {})
        state = st.get("state", "?")
        self.query_one("#entity_title", Static).update(f"{icon_for(eid)} {friendly_name(st)}")
        self.query_one("#entity_state", Static).update(
            Text(f"État : {state}    ·    {eid}", style=state_style(state))
        )
        grid = Table.grid(padding=(0, 1))
        grid.add_column(style="dim")
        grid.add_column()
        for key in sorted(attrs):
            if key == "friendly_name":
                continue
            value = attrs[key]
            if isinstance(value, (list, dict)):
                value = json.dumps(value, ensure_ascii=False)
            grid.add_row(str(key), str(value))
        self.query_one("#attributes", Static).update(grid)
        for index, action in enumerate(actions_for(st)):
            if action.param is not None:
                self._mount_param(params_box, st, action.param, index)
            else:
                self._widget_seq += 1
                button = Button(action.label, id=f"act-{self._widget_seq}", classes="action-btn")
                button.action_spec = action
                actions_box.mount(button)

    def _mount_param(self, container: Vertical, entity: dict, param: Param, index: int) -> None:
        eid = entity["entity_id"]
        self._widget_seq += 1
        seq = self._widget_seq
        down = Button("−", id=f"param-{seq}-down", classes="step-btn")
        up = Button("+", id=f"param-{seq}-up", classes="step-btn")
        field = Input(value=str(param.current(entity)), type="number", id=f"param-{seq}-input")
        for widget, p in ((down, param), (up, param), (field, param)):
            widget.param_spec = p
            widget.param_entity = eid
        container.mount(Horizontal(Label(param.label), down, field, up, id=f"param-{seq}", classes="param-row"))

    @on(Button.Pressed, "#actions .action-btn")
    def _on_action_pressed(self, event: Button.Pressed) -> None:
        spec: Action = event.button.action_spec
        eid = self.selected
        if not eid:
            return
        domain = spec.domain or domain_of(eid)
        self.run_worker(self.do_service(domain, spec.service, eid, dict(spec.data)))

    @on(Button.Pressed, "#params .step-btn")
    def _on_step_pressed(self, event: Button.Pressed) -> None:
        button = event.button
        param: Param = button.param_spec
        eid = button.param_entity
        parent = button.parent
        field = parent.query_one(Input) if isinstance(parent, Widget) else None
        if field is None:
            return
        try:
            value = float(field.value)
        except ValueError:
            value = param.current(self.states.get(eid, {}))
        step = param.step if button.id.endswith("-up") else -param.step
        value = max(param.minimum, min(param.maximum, value + step))
        field.value = str(param.convert(value)) if param.convert(value) != value else str(value)
        self.run_worker(self.apply_param(param, eid, value))

    @on(Input.Submitted, "#params Input")
    def _on_param_submitted(self, event: Input.Submitted) -> None:
        field = event.input
        param: Param = field.param_spec
        eid = field.param_entity
        try:
            value = float(field.value.replace(",", "."))
        except ValueError:
            self.notify(f"valeur invalide : {field.value!r}", severity="error")
            return
        value = max(param.minimum, min(param.maximum, value))
        self.run_worker(self.apply_param(param, eid, value))

    async def apply_param(self, param: Param, entity_id: str, value: float) -> None:
        domain = param.domain or domain_of(entity_id)
        await self.do_service(domain, param.service, entity_id, {param.key: param.convert(value)})

    # ------------------------------------------------------------ services

    async def do_service(self, domain: str, service: str, entity_id: str, data: dict | None = None) -> None:
        payload = dict(data or {})
        payload["entity_id"] = entity_id
        try:
            await self.client.call_service(domain, service, payload)
        except HAError as exc:
            self.notify(f"{domain}.{service} sur {entity_id} : {exc}", title="❌ Erreur", severity="error", timeout=8)
        except Exception as exc:  # non connecté, etc.
            self.notify(f"{domain}.{service} : {exc}", title="❌ Erreur", severity="error", timeout=8)

    # -------------------------------------------------------------- search

    @on(Input.Changed, "#search")
    def _on_search_changed(self, event: Input.Changed) -> None:
        self.apply_query(event.value)

    @on(Input.Submitted, "#search")
    def _on_search_submitted(self, event: Input.Submitted) -> None:
        visible = self.visible_entities()
        if visible:
            self.select_entity(visible[0][0])
        self.query_one("#entities", DataTable).focus()

    def apply_query(self, query: str) -> None:
        self.query = query
        self.refresh_entity_table()

    # ------------------------------------------------------------- command

    @on(Input.Submitted, "#command")
    def _on_command_submitted(self, event: Input.Submitted) -> None:
        line = event.value.strip()
        event.input.value = ""
        if line:
            self.run_command(line)

    def run_command(self, line: str) -> None:
        try:
            parsed = parse_command(line)
        except CommandError as exc:
            self.notify(f"❌ {exc}", severity="error")
            return
        if parsed.verb in META_VERBS:
            self.run_meta(parsed.verb)
            return
        try:
            domain, service, eid, data = resolve_command(parsed, self.states)
        except CommandError as exc:
            self.notify(f"❌ {exc}", severity="error")
            return
        self.run_worker(self.do_service(domain, service, eid, data))

    def run_meta(self, verb: str) -> None:
        if verb in ("quit", "quitter", "exit"):
            self.exit()
        elif verb in ("updates", "miseajour", "maj"):
            self.action_updates()
        elif verb in ("events", "journal"):
            self.action_toggle_events()
        elif verb in ("reconnect", "reconnecter"):
            self.action_reconnect()
        elif verb in ("all", "tout"):
            self.action_toggle_passive()
        elif verb in ("ls", "liste"):
            self.notify(f"{len(self.visible_entities())} item(s) affiché(s) sur {len(self.states)}", timeout=4)
        elif verb in ("graphs", "graphique", "graphiques"):
            self.action_graphs()
        elif verb in ("help", "aide"):
            self.action_help()

    # ------------------------------------------------------------- journal

    def log_event(self, entity_id: str, old: str | None, new: str | None) -> None:
        log_widget = self.query_one("#event_log", RichLog)
        timestamp = datetime.now().strftime("%H:%M:%S")
        st = self.states.get(entity_id) or {"entity_id": entity_id, "attributes": {}}
        name = friendly_name(st)
        line = Text()
        line.append(f"{timestamp} ", style="dim")
        line.append(f"{icon_for(entity_id)} {name} : ")
        line.append(f"{old or '∅'} → ", style="bold")
        line.append(str(new), style=state_style(new))
        log_widget.write(line)

    # ------------------------------------------------------------- actions

    def action_focus_search(self) -> None:
        self.query_one("#search", Input).focus()

    def action_focus_command(self) -> None:
        self.query_one("#command", Input).focus()

    def action_updates(self) -> None:
        self.push_screen(UpdatesScreen())

    def action_toggle_events(self) -> None:
        panel = self.query_one("#events_panel")
        panel.display = not panel.display

    def action_toggle_selected(self) -> None:
        if self.selected:
            self.run_worker(self.do_service("homeassistant", "toggle", self.selected))

    def action_toggle_passive(self) -> None:
        self.show_passive = not self.show_passive
        self.notify(
            f"Items passifs {'affichés' if self.show_passive else 'masqués'} (a pour changer)",
            timeout=3,
        )
        self.refresh_entity_table()

    def action_reconnect(self) -> None:
        self.notify("Reconnexion…", timeout=3)
        self.run_worker(self._reconnect())

    async def _reconnect(self) -> None:
        await self.client.reconnect()

    def action_graphs(self) -> None:
        self.push_screen(GraphsScreen())

    def action_help(self) -> None:
        self.push_screen(HelpScreen())

    def action_focus_table(self) -> None:
        if isinstance(self.focused, Input):
            self.query_one("#entities", DataTable).focus()

    @on(Button.Pressed, "#update_banner")
    def _on_banner_pressed(self, event: Button.Pressed) -> None:
        self.action_updates()

    # ------------------------------------------------------ command palette

    def get_system_commands(self, screen) -> list:
        yield from super().get_system_commands(screen)
        yield SystemCommand("Basculer un item…", "recherche floue, puis on/off", self._pick_toggle)
        yield SystemCommand("Ouvrir un item…", "recherche floue, puis affiche le détail", self._pick_open)
        yield SystemCommand("Mises à jour", "voir et lancer les mises à jour", self.action_updates)
        yield SystemCommand("Journal d'événements", "afficher/masquer le journal", self.action_toggle_events)
        yield SystemCommand("Tous les items", "afficher aussi capteurs, météo, personnes…", self.action_toggle_passive)
        yield SystemCommand("Reconnecter", "forcer la reconnexion WebSocket", self.action_reconnect)
        yield SystemCommand("Aide", "raccourcis et commandes", self.action_help)

    def _pick_toggle(self) -> None:
        def done(entity_id: str | None) -> None:
            if entity_id:
                self.select_entity(entity_id)
                self.run_worker(self.do_service("homeassistant", "toggle", entity_id))
        self.push_screen(EntityPicker("Basculer quel item ?"), done)

    def _pick_open(self) -> None:
        def done(entity_id: str | None) -> None:
            if entity_id:
                self.apply_query("")
                self.select_entity(entity_id)
                self.refresh_entity_table()
        self.push_screen(EntityPicker("Ouvrir quel item ?"), done)
