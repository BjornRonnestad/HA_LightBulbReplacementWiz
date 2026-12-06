"""Exercise live diagnostics through Home Assistant's options flow."""

import json
from types import SimpleNamespace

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
