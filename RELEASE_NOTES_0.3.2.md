# Light Bulb Replacement Wizard 0.3.2

Automatic diagnostics now keep a separate list of lights that were unavailable
or had an unknown state when the session started. The list remains visible
when the timeline fills up. If a light entity is removed and returns during
the same session, the timeline shows both events, including a return directly
to `on` or `off`.

Home Assistant **2026.10 or newer** is required. Update through HACS and restart
Home Assistant. See the
[diagnostics guide](https://github.com/BjornRonnestad/HA_LightBulbReplacementWiz/blob/0.3.2/README.md#diagnose-a-bulb-that-stops-responding)
for setup details.

The fixes were tested with Home Assistant Core and simulated light states.
Physical hardware validation of the diagnostics is pending.
