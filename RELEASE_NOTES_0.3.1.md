# Light Bulb Replacement Wizard 0.3.1

You can now start diagnostics even when you do not know which bulb is failing.
Leave the light selection empty to see which lights are unavailable or unknown
at the start, and follow availability changes across all lights during the
session. Select individual lights for a detailed timeline of their on/off,
brightness, color and effect changes.

Home Assistant **2026.10 or newer** is required. Update through HACS and restart
Home Assistant. See the
[diagnostics guide](https://github.com/BjornRonnestad/HA_LightBulbReplacementWiz/blob/0.3.1/README.md#diagnose-a-bulb-that-stops-responding)
for ZHA and Zigbee2MQTT logging setup.

Automatic light monitoring was tested with Home Assistant Core and simulated
light states. Physical hardware validation of the diagnostics is pending.
