# Light Bulb Replacement Wizard 0.3.0

Use **Configure → Start diagnostics** to capture a live timeline while you
reproduce a lighting fault. Select at least one light, then choose **Stop
diagnostics** to see its availability, on/off, brightness, color and effect
changes. Sessions stop automatically after 10 minutes.

- **ZHA and Home Assistant Core** warnings and errors are included when
  `system_log.fire_event` is enabled.
- **Zigbee2MQTT** can add MQTT connection changes, bridge status and logs
  published under your bridge's MQTT base topic. A retained status shows
  the last published bridge state.
- The timeline keeps up to 100 entries, with space reserved for light
  changes, connection changes, and warnings or errors during busy periods.

Home Assistant **2026.10 or newer** is required. Update through HACS and
restart Home Assistant. See the [diagnostics guide](https://github.com/BjornRonnestad/HA_LightBulbReplacementWiz/blob/0.3.0/README.md#diagnose-a-bulb-that-stops-responding)
for configuration details.

The new diagnostics were tested with Home Assistant Core and simulated MQTT
traffic. Physical validation of the new diagnostics is pending. The previous
physical ZHA replacement test covered bulb replacement.
