"""Collect a bounded, read-only timeline while the user reproduces a fault."""

import asyncio
import json
from collections import deque
from datetime import datetime, timedelta

from homeassistant.components.light.const import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_HS_COLOR,
    ATTR_RGB_COLOR,
    ATTR_RGBW_COLOR,
    ATTR_RGBWW_COLOR,
    ATTR_XY_COLOR,
)
from homeassistant.components.system_log import EVENT_SYSTEM_LOG
from homeassistant.const import EVENT_STATE_CHANGED, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.util import dt as dt_util

from .replacement import ReplacementError

DURATION = timedelta(minutes=10)
_UNAVAILABLE_STATES = {STATE_UNAVAILABLE, STATE_UNKNOWN}
_EVENT_LIMITS = {"session": 2, "light": 40, "connection": 15, "warning": 30, "log": 13}
_LIGHT_ATTRIBUTES = (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_HS_COLOR,
    ATTR_RGB_COLOR,
    ATTR_RGBW_COLOR,
    ATTR_RGBWW_COLOR,
    ATTR_XY_COLOR,
)
_LOGGER_PREFIXES = (
    "homeassistant.components.zha",
    "homeassistant.components.mqtt",
    "custom_components.light_bulb_replacement",
    "zha",
    "zigpy",
    "bellows",
)


class DiagnosticSession:
    """Keep recent events in memory and release listeners on stop or timeout."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.active = True
        self._events: dict[str, deque[tuple[datetime, int, str]]] = {
            kind: deque(maxlen=limit) for kind, limit in _EVENT_LIMITS.items()
        }
        self._initial_unavailable: dict[str, str] = {}
        self._removed_lights: set[str] = set()
        self._recorded = 0
        self._dropped = 0
        self._listeners: list[CALLBACK_TYPE] = []

    async def async_start(self, lights: list[str], base_topic: str) -> None:
        """Observe light changes and enabled log sources."""
        scope = "selected lights" if lights else "all lights, availability"
        self._record("session", f"Session | started ({scope})")
        self._listeners.extend(
            (
                self.hass.bus.async_listen(EVENT_SYSTEM_LOG, self._core_log),
                async_call_later(self.hass, DURATION, self._expire),
            )
        )
        if lights:
            self._listeners.append(
                async_track_state_change_event(self.hass, lights, self._light_state)
            )
            for entity_id in lights:
                state = self.hass.states.get(entity_id)
                initial = state.state if state else "missing"
                self._record("light", f"{entity_id} | initial state: {initial}")
        else:
            self._listeners.append(
                self.hass.bus.async_listen(
                    EVENT_STATE_CHANGED,
                    self._light_availability,
                    event_filter=self._is_light_availability_change,
                )
            )
            self._initial_unavailable = {
                state.entity_id: state.state
                for state in self.hass.states.async_all("light")
                if state.state in _UNAVAILABLE_STATES
            }
        if not base_topic:
            return
        if "mqtt" not in self.hass.config.components:
            raise ReplacementError("diagnostics_mqtt_unavailable")
        from homeassistant.components import mqtt

        try:
            self._mqtt_connection(mqtt.is_connected(self.hass))
            self._listeners.append(
                mqtt.async_subscribe_connection_status(self.hass, self._mqtt_connection)
            )
            async with asyncio.timeout(10):
                for suffix, handler in (
                    ("logging", self._bridge_log),
                    ("state", self._bridge_state),
                ):
                    remove = await mqtt.async_subscribe(
                        self.hass, f"{base_topic}/bridge/{suffix}", handler
                    )
                    if not self.active:
                        remove()
                        return
                    self._listeners.append(remove)
        except (HomeAssistantError, KeyError, TimeoutError) as err:
            raise ReplacementError("diagnostics_mqtt_unavailable") from err

    def _record(self, kind: str, text: str, when: datetime | None = None) -> None:
        if self.active:
            events = self._events[kind]
            self._dropped += len(events) == events.maxlen
            events.append(
                (when or dt_util.utcnow(), self._recorded, " ".join(text.split())[:400])
            )
            self._recorded += 1

    @callback
    def _core_log(self, event: Event) -> None:
        name = event.data.get("name", "")
        if not any(
            name == prefix or name.startswith(f"{prefix}.")
            for prefix in _LOGGER_PREFIXES
        ):
            return
        messages = event.data.get("message")
        if isinstance(messages, list) and messages and isinstance(messages[-1], str):
            self._record(
                "warning",
                f"Core | {event.data.get('level', '')} | {name} | {messages[-1]}",
                event.time_fired,
            )

    @staticmethod
    @callback
    def _is_light_availability_change(data: EventStateChangedData) -> bool:
        if not data["entity_id"].startswith("light."):
            return False
        old, new = data["old_state"], data["new_state"]
        # Include entity creation so the listener can detect a return.
        if old is None or new is None:
            return True
        return old.state != new.state and (
            old.state in _UNAVAILABLE_STATES or new.state in _UNAVAILABLE_STATES
        )

    @callback
    def _light_availability(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        old, new = event.data["old_state"], event.data["new_state"]
        if new is None:
            self._removed_lights.add(entity_id)
        elif old is None:
            returned = entity_id in self._removed_lights
            self._removed_lights.discard(entity_id)
            if not returned and new.state not in _UNAVAILABLE_STATES:
                return
        previous = old.state if old else "missing"
        current = new.state if new else "missing"
        self._record(
            "light",
            f"{entity_id} | {previous} → {current}",
            event.time_fired,
        )

    @callback
    def _light_state(self, event: Event) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        previous = old.state if old else "missing"
        current = new.state if new else "missing"
        changes = []
        if previous != current:
            changes.append(f"{previous} → {current}")
        if old is not None and new is not None:
            for attribute in _LIGHT_ATTRIBUTES:
                before = old.attributes.get(attribute)
                after = new.attributes.get(attribute)
                if before != after:
                    changes.append(f"{attribute}: {before} → {after}")
        if changes:
            self._record(
                "light",
                f"{event.data['entity_id']} | {'; '.join(changes)}",
                event.time_fired,
            )

    @callback
    def _mqtt_connection(self, connected: bool) -> None:
        self._record(
            "connection", f"MQTT | {'connected' if connected else 'disconnected'}"
        )

    @staticmethod
    def _bridge_payload(message) -> dict:
        try:
            data = json.loads(message.payload)
        except (TypeError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    @callback
    def _bridge_log(self, message) -> None:
        if message.retain:
            return
        data = self._bridge_payload(message)
        if isinstance(text := data.get("message"), str):
            level = data.get("level", "")
            kind = "warning" if level in ("warning", "warn", "error") else "log"
            self._record(kind, f"Zigbee2MQTT | {level} | {text}")

    @callback
    def _bridge_state(self, message) -> None:
        state = self._bridge_payload(message).get("state")
        if state in ("online", "offline"):
            origin = " (retained)" if message.retain else ""
            self._record("connection", f"Zigbee2MQTT bridge | {state}{origin}")

    @callback
    def _expire(self, _now: datetime) -> None:
        self.close("time limit reached")

    @callback
    def close(self, reason: str = "stopped") -> None:
        """Stop collecting and remove subscriptions. Keep the report readable."""
        if self.active:
            self._record("session", f"Session | {reason}")
            self.active = False
            for remove in reversed(self._listeners):
                remove()
            self._listeners.clear()
            self._removed_lights.clear()

    def report(self) -> str:
        """Return the timeline in Home Assistant's configured time zone."""
        lines = [
            f"{dt_util.as_local(when).isoformat(timespec='seconds')} | {text}"
            for when, _, text in sorted(
                event for events in self._events.values() for event in events
            )
        ]
        if self._dropped:
            lines.insert(0, f"Earlier entries omitted: {self._dropped}")
        if self._initial_unavailable:
            initial_states = [
                f"{entity_id} | initial state: {state}"
                for entity_id, state in sorted(self._initial_unavailable.items())
            ]
            lines[:0] = ["Unavailable or unknown lights at start", *initial_states, ""]
        return "\n".join(lines)
