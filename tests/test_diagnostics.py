"""Exercise live diagnostics through Home Assistant's options flow."""

import json
from types import SimpleNamespace

import pytest
from homeassistant.components import mqtt
from homeassistant.components.system_log import EVENT_SYSTEM_LOG
from homeassistant.helpers.dispatcher import async_dispatcher_send


async def test_diagnostics_timeline_and_unsubscribe(wizard, monkeypatch):
    hass, _, manager, old, new, entry = wizard
    subscriptions = {}
    hass.config.components.add("mqtt")
    monkeypatch.setattr(mqtt, "is_connected", lambda hass: True)

    async def subscribe(hass, topic, receive):
        subscriptions[topic] = receive
        return lambda: subscriptions.pop(topic)

    monkeypatch.setattr(mqtt, "async_subscribe", subscribe)
    flows = hass.config_entries.options
    result = await flows.async_init(entry.entry_id)
    flow_id = result["flow_id"]
    await flows.async_configure(flow_id, {"next_step_id": "diagnostics"})
    result = await flows.async_configure(
        flow_id, {"lights": [old.entity_id], "base_topic": "house/zigbee"}
    )
    assert result["step_id"] == "diagnostics_stop"

    def receive(suffix, data, retain=False):
        subscriptions[f"house/zigbee/bridge/{suffix}"](
            SimpleNamespace(payload=json.dumps(data), retain=retain)
        )

    receive("state", {"state": "online"}, retain=True)
    receive("logging", {"level": "error", "message": "no ACK"})
    receive("logging", {"message": "stale log"}, retain=True)
    hass.bus.async_fire(
        EVENT_SYSTEM_LOG,
        {"name": "zigpy.application", "level": "WARNING", "message": ["timeout"]},
    )
    hass.bus.async_fire(
        EVENT_SYSTEM_LOG, {"name": "unrelated", "message": ["unrelated warning"]}
    )
    async_dispatcher_send(hass, mqtt.MQTT_CONNECTION_STATE, False)
    hass.states.async_set(old.entity_id, "unavailable")
    hass.states.async_set(new.entity_id, "unavailable")
    await hass.async_block_till_done()

    for index in range(110):
        receive("logging", {"level": "info", "message": f"routine message {index:03}"})

    result = await flows.async_configure(flow_id, {})
    assert result["step_id"] == "diagnostics_report"
    field = next(iter(result["data_schema"].schema))
    report = field.description["suggested_value"]
    assert "Zigbee2MQTT bridge | online (retained)" in report
    assert "Zigbee2MQTT | error | no ACK" in report
    assert "Core | WARNING | zigpy.application | timeout" in report
    assert "MQTT | disconnected" in report
    assert f"{old.entity_id} | off → unavailable" in report
    assert new.entity_id not in report
    assert "routine message 109" in report
    assert "routine message 000" not in report
    assert "Earlier entries omitted:" in report
    assert len(report.splitlines()) <= 101
    assert "stale log" not in report
    assert "unrelated warning" not in report
    assert not subscriptions
    assert not manager.diagnostic_session.active
    assert manager.journal is None

    hass.states.async_set(old.entity_id, "on")
    await hass.async_block_till_done()
    assert manager.diagnostic_session.report() == report
    result = await flows.async_configure(flow_id, {"timeline": report})
    assert result["type"] == "menu"


async def test_aborting_flow_stops_diagnostics(wizard):
    hass, _, manager, old, _, entry = wizard
    flows = hass.config_entries.options
    result = await flows.async_init(entry.entry_id)
    flow_id = result["flow_id"]
    await flows.async_configure(flow_id, {"next_step_id": "diagnostics"})
    result = await flows.async_configure(flow_id, {"lights": [old.entity_id]})
    assert result["step_id"] == "diagnostics_stop"
    assert manager.diagnostic_session.active
    flows.async_abort(flow_id)
    assert not manager.diagnostic_session.active


async def test_diagnostics_records_selected_light_attribute_changes(wizard):
    hass, _, _, old, _, entry = wizard
    flows = hass.config_entries.options
    result = await flows.async_init(entry.entry_id)
    flow_id = result["flow_id"]
    await flows.async_configure(flow_id, {"next_step_id": "diagnostics"})
    initial = {"brightness": 25, "color_temp_kelvin": 2700, "effect": "none"}
    hass.states.async_set(old.entity_id, "on", initial)
    result = await flows.async_configure(flow_id, {"lights": [old.entity_id]})
    assert result["step_id"] == "diagnostics_stop"

    changed = {"brightness": 150, "color_temp_kelvin": 4000, "effect": "pulse"}
    hass.states.async_set(old.entity_id, "on", changed)
    hass.states.async_set(old.entity_id, "on", {**changed, "friendly_name": "Renamed"})
    hass.states.async_set(
        old.entity_id, "on", {"brightness": 150, "hs_color": (120, 80)}
    )
    await hass.async_block_till_done()

    result = await flows.async_configure(flow_id, {})
    field = next(iter(result["data_schema"].schema))
    report = field.description["suggested_value"]
    assert "brightness: 25 → 150" in report
    assert "color_temp_kelvin: 2700 → 4000" in report
    assert "effect: none → pulse" in report
    assert "hs_color: None → (120, 80)" in report
    assert "Renamed" not in report
    assert report.count(f"{old.entity_id} |") == 3


@pytest.mark.parametrize("inputs", [{}, {"lights": []}], ids=["omitted", "empty"])
async def test_diagnostics_monitors_all_light_availability(wizard, inputs):
    hass, _, manager, old, new, entry = wizard
    hass.states.async_set(old.entity_id, "unavailable")
    hass.states.async_set("sensor.unavailable", "unavailable")

    flows = hass.config_entries.options
    result = await flows.async_init(entry.entry_id)
    flow_id = result["flow_id"]
    await flows.async_configure(flow_id, {"next_step_id": "diagnostics"})
    result = await flows.async_configure(flow_id, inputs)
    assert result["step_id"] == "diagnostics_stop"

    hass.states.async_set(old.entity_id, "on")
    hass.states.async_set(new.entity_id, "on", {"brightness": 10})
    hass.states.async_set(new.entity_id, "on", {"brightness": 200})
    hass.states.async_set(new.entity_id, "unknown")
    hass.states.async_set("light.newly_discovered", "unavailable")
    hass.states.async_set("light.newly_discovered", "off")
    hass.states.async_remove("light.newly_discovered")
    hass.states.async_set("light.newly_discovered", "on")
    hass.states.async_set("light.new_and_available", "on")
    hass.states.async_set("sensor.unavailable", "ready")
    hass.bus.async_fire(
        EVENT_SYSTEM_LOG,
        {"name": "zigpy.application", "level": "WARNING", "message": ["timeout"]},
    )
    await hass.async_block_till_done()

    result = await flows.async_configure(flow_id, {})
    assert result["step_id"] == "diagnostics_report"
    field = next(iter(result["data_schema"].schema))
    report = field.description["suggested_value"]
    assert "Session | started (all lights, availability)" in report
    assert f"{old.entity_id} | initial state: unavailable" in report
    assert f"{old.entity_id} | unavailable → on" in report
    assert f"{new.entity_id} | on → unknown" in report
    assert "light.newly_discovered | missing → unavailable" in report
    assert "light.newly_discovered | unavailable → off" in report
    assert "light.newly_discovered | off → missing" in report
    assert "light.newly_discovered | missing → on" in report
    assert report.index("off → missing") < report.index("missing → on")
    assert "light.new_and_available" not in report
    assert "Core | WARNING | zigpy.application | timeout" in report
    assert "off → on" not in report
    assert "brightness" not in report
    assert "sensor.unavailable" not in report

    hass.states.async_set(new.entity_id, "on")
    await hass.async_block_till_done()
    assert manager.diagnostic_session.report() == report


async def test_diagnostics_preserves_initial_unavailable_lights(wizard):
    hass, _, _, old, new, entry = wizard
    hass.states.async_set(old.entity_id, "unavailable")
    hass.states.async_set("light.initially_unknown", "unknown")

    flows = hass.config_entries.options
    result = await flows.async_init(entry.entry_id)
    flow_id = result["flow_id"]
    await flows.async_configure(flow_id, {"next_step_id": "diagnostics"})
    result = await flows.async_configure(flow_id, {})
    assert result["step_id"] == "diagnostics_stop"

    for _ in range(25):
        hass.states.async_set(new.entity_id, "unavailable")
        hass.states.async_set(new.entity_id, "off")
    await hass.async_block_till_done()

    result = await flows.async_configure(flow_id, {})
    field = next(iter(result["data_schema"].schema))
    report = field.description["suggested_value"]
    assert f"{old.entity_id} | initial state: unavailable" in report
    assert "light.initially_unknown | initial state: unknown" in report
    assert f"{new.entity_id} | unavailable → off" in report
    assert "Earlier entries omitted: 10" in report
