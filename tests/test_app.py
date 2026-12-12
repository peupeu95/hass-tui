import asyncio

from textual.widgets import Button, DataTable, Input, RichLog, SelectionList

from hass_tui.app import HassApp
from hass_tui.screens import EntityPicker, UpdatesScreen
from tests.conftest import make_config


async def wait_for(predicate, timeout=5.0, interval=0.05):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return True
        await asyncio.sleep(interval)
    return False


def row_ids(app: HassApp) -> set[str]:
    table = app.query_one("#entities", DataTable)
    return {str(key.value) for key in table.rows}


async def test_states_loaded_and_list_filtered(mock_ha):
    app = HassApp(make_config(mock_ha))
    async with app.run_test(size=(120, 40)) as pilot:
        await asyncio.wait_for(app._loaded.wait(), 5)
        await pilot.pause()
        ids = row_ids(app)
        assert "light.salon" in ids
        assert "cover.volet_salon" in ids
        # les items passifs sont masqués par défaut
        assert "sensor.temperature_salon" not in ids
        assert "update.home_assistant_core" not in ids

        app.apply_query("salon")
        await pilot.pause()
        assert row_ids(app) == {"light.salon", "cover.volet_salon", "media_player.tv"}

        app.apply_query("lumiere")  # accent facultatif
        await pilot.pause()
        assert "light.salon" in row_ids(app) or "light.cuisine" in row_ids(app)

        app.apply_query("")
        app.show_passive = True
        app.refresh_entity_table()
        await pilot.pause()
        assert "sensor.temperature_salon" in row_ids(app)


async def test_command_toggle_and_event_log(mock_ha):
    app = HassApp(make_config(mock_ha))
    async with app.run_test(size=(120, 40)) as pilot:
        await asyncio.wait_for(app._loaded.wait(), 5)
        await pilot.pause()
        app.action_toggle_events()  # ouvre le journal (les écritures RichLog sont différées tant qu'il est caché)
        await pilot.pause()
        assert mock_ha.states["light.salon"]["state"] == "on"

        app.run_command("toggle light.salon")
        assert await wait_for(lambda: mock_ha.states["light.salon"]["state"] == "off")
        assert await wait_for(lambda: app.states["light.salon"]["state"] == "off")

        log = app.query_one("#event_log", RichLog)
        assert any("salon" in strip.text and "on" in strip.text and "off" in strip.text for strip in log.lines)

        app.run_command("set volet_salon 40")
        assert await wait_for(
            lambda: mock_ha.states["cover.volet_salon"]["attributes"]["current_position"] == 40
        )

        app.run_command("commande_invalide xyz")
        await pilot.pause()


async def test_notification_on_external_state_change(mock_ha):
    app = HassApp(make_config(mock_ha))
    notifications = []
    async with app.run_test(size=(120, 40)) as pilot:
        app.notify = lambda *a, **k: notifications.append((a, k))  # type: ignore[method-assign]
        await asyncio.wait_for(app._loaded.wait(), 5)
        await pilot.pause()
        app.action_toggle_events()
        await pilot.pause()

        await mock_ha.push_state_change("light.cuisine", "on")
        assert await wait_for(lambda: app.states["light.cuisine"]["state"] == "on")
        await pilot.pause()
        assert any("cuisine" in str(args[0]) and "off" in str(args[0]) and "on" in str(args[0])
                   for args, _ in notifications)

        await mock_ha.push_state_change("cover.volet_chambre", "open", current_position=100)
        assert await wait_for(lambda: app.states["cover.volet_chambre"]["state"] == "open")
        log = app.query_one("#event_log", RichLog)
        assert any("chambre" in strip.text for strip in log.lines)


async def test_update_banner_and_install(mock_ha):
    app = HassApp(make_config(mock_ha))
    async with app.run_test(size=(120, 40)) as pilot:
        await asyncio.wait_for(app._loaded.wait(), 5)
        await pilot.pause()
        banner = app.query_one("#update_banner", Button)
        assert banner.display is True
        assert "1" in str(banner.label)

        app.action_updates()
        await pilot.pause()
        assert isinstance(app.screen, UpdatesScreen)
        screen = app.screen
        table = screen.query_one("#updates_table", DataTable)
        # par défaut, seules les mises à jour disponibles (state == "on") sont listées
        assert table.row_count == 1
        # "a" / bouton « Tout afficher » : toutes les entités update
        screen.action_toggle_all()
        await pilot.pause()
        assert table.row_count == 2
        screen.action_toggle_all()
        await pilot.pause()
        assert table.row_count == 1

        screen._current = "update.home_assistant_core"
        await screen.install_selected()
        await pilot.pause()
        assert mock_ha.states["update.home_assistant_core"]["state"] == "off"
        assert await wait_for(lambda: app.states["update.home_assistant_core"]["state"] == "off")
        await pilot.pause()
        # le bandeau disparaît quand plus aucune mise à jour n'est en attente
        assert await wait_for(lambda: app.query_one("#update_banner", Button).display is False)
        app.pop_screen()
        await pilot.pause()


async def test_entity_picker_fuzzy_search(mock_ha):
    app = HassApp(make_config(mock_ha))
    results = []
    async with app.run_test(size=(120, 40)) as pilot:
        await asyncio.wait_for(app._loaded.wait(), 5)
        await pilot.pause()
        app.push_screen(EntityPicker("test"), results.append)
        await pilot.pause()
        picker = app.screen
        assert isinstance(picker, EntityPicker)
        picker.refresh_results("volet")
        await pilot.pause()
        options = picker.query_one("#picker_list", SelectionList)
        values = [opt.value for opt in options.options]
        assert set(values) == {"cover.volet_salon", "cover.volet_chambre"}
        picker.refresh_results("lumiere salon")
        values = [opt.value for opt in options.options]
        assert values[0] == "light.salon"
        picker.dismiss(values[0])
        await pilot.pause()
        assert results == ["light.salon"]


async def test_select_entity_shows_actions(mock_ha):
    app = HassApp(make_config(mock_ha))
    async with app.run_test(size=(120, 40)) as pilot:
        await asyncio.wait_for(app._loaded.wait(), 5)
        await pilot.pause()
        app.select_entity("light.salon")
        await pilot.pause()
        labels = [str(b.label) for b in app.query_one("#actions").query(Button)]
        assert any("Basculer" in label for label in labels)
        assert any("Allumer" in label for label in labels)
        # un paramètre numérique (luminosité) est proposé
        assert app.query_one("#params").query(Input)

        app.select_entity("cover.volet_chambre")
        await pilot.pause()
        labels = [str(b.label) for b in app.query_one("#actions").query(Button)]
        assert any("Ouvrir" in label for label in labels)
        assert any("Fermer" in label for label in labels)

        # les items passifs n'ont pas d'action
        app.states["sensor.x"] = {"entity_id": "sensor.x", "state": "1", "attributes": {"friendly_name": "X"}}
        app.select_entity("sensor.x")
        await pilot.pause()
        assert not list(app.query_one("#actions").query(Button))


async def test_events_panel_toggle(mock_ha):
    app = HassApp(make_config(mock_ha))
    async with app.run_test(size=(120, 40)) as pilot:
        await asyncio.wait_for(app._loaded.wait(), 5)
        await pilot.pause()
        panel = app.query_one("#events_panel")
        assert panel.display is False
        app.action_toggle_events()
        await pilot.pause()
        assert panel.display is True


async def test_param_input_applies_service(mock_ha):
    app = HassApp(make_config(mock_ha))
    async with app.run_test(size=(120, 40)) as pilot:
        await asyncio.wait_for(app._loaded.wait(), 5)
        await pilot.pause()
        app.select_entity("light.salon")
        await pilot.pause()
        field = app.query_one("#params Input", Input)
        field.value = "42"
        await app.apply_param(field.param_spec, "light.salon", 42.0)
        assert await wait_for(
            lambda: mock_ha.states["light.salon"]["attributes"].get("brightness") == round(42 / 100 * 255)
        )


async def test_keyboard_flow_end_to_end(mock_ha):
    from hass_tui.screens import UpdatesScreen as US
    app = HassApp(make_config(mock_ha))
    async with app.run_test(size=(120, 40)) as pilot:
        await asyncio.wait_for(app._loaded.wait(), 5)
        await pilot.pause()
        # "/" concentre la recherche, on tape une requête floue
        await pilot.press("/")
        assert app.focused is app.query_one("#search", Input)
        await pilot.press(*"volet")
        await pilot.pause()
        assert row_ids(app) == {"cover.volet_salon", "cover.volet_chambre"}
        # Entrée sélectionne le premier résultat et rend le focus à la liste
        await pilot.press("enter")
        await pilot.pause()
        assert app.selected in {"cover.volet_salon", "cover.volet_chambre"}
        assert app.focused is app.query_one("#entities", DataTable)
        # "t" bascule l'item sélectionné
        before = mock_ha.states[app.selected]["state"]
        await pilot.press("t")
        assert await wait_for(lambda: mock_ha.states[app.selected]["state"] != before)
        # "u" ouvre l'écran des mises à jour, Échap le ferme
        await pilot.press("u")
        await pilot.pause()
        assert isinstance(app.screen, US)
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, US)
        # ":" puis commande "off <item>"
        await pilot.press(":")
        assert app.focused is app.query_one("#command", Input)
        await pilot.press(*f"off {app.selected}")
        await pilot.press("enter")
        assert await wait_for(lambda: mock_ha.states[app.selected]["state"] == "off")
