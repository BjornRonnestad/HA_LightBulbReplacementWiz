# Releasing Light Bulb Replacement Wizard

The integration is listed in the shared Home Assistant Marketplace and HACS
catalog.

## Repository settings

Keep the repository public, unarchived and with Issues enabled. In GitHub's
repository **About** settings, use a descriptive summary, for example:

> Replace Home Assistant light bulbs while preserving entity IDs, with optional ZHA and Zigbee2MQTT binding and group migration.

Add topics such as `home-assistant`, `hacs`, `custom-integration`, `zigbee`,
`zha` and `zigbee2mqtt`. The MIT license is provided in `LICENSE`.

## Release checklist

1. Update `version` in `custom_components/light_bulb_replacement/manifest.json`
   and `pyproject.toml`, run `uv lock`, and update the README version and release
   notes. Use the same version for the Git tag, without reusing an existing tag.
2. Run `uv sync --frozen`, `uv run pytest -q`, `uv run ruff check .` and
   `uv run ruff format --check .` on Linux with Python 3.14.2 or newer.
3. Merge the release changes and require successful **Tests**, **HACS** and
   **Hassfest** jobs on that exact commit. Do not ignore HACS checks.
4. Publish a normal GitHub release from that commit. Describe changes,
   installation requirements and the physical-hardware testing limitations.
   Marketplace and HACS install the integration from the source tree; no custom
   ZIP attachment is required.
5. Test installation and upgrade through Marketplace and, where supported, HACS.
   Restart Home Assistant when required, then verify setup and the Configure
   flow. Check replacement and recovery on physical hardware before claiming
   hardware validation.

## Catalog listing

The integration was added to the shared catalog in
[hacs/default#12954](https://github.com/hacs/default/pull/12954). Normal releases
do not require another catalog submission.

The bundled `custom_components/light_bulb_replacement/brand/icon.png` supplies
the integration brand asset. See the
[Marketplace catalog guide](https://contributors.home-assistant.io/marketplace/guides/catalog/)
for catalog maintenance.
