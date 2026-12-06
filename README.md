# brain_zero for Home Assistant

The Home Assistant integration for [brain_zero](https://github.com/mjpalmowski/brain_zero), the Wi-Fi dongle for a single Victron MultiPlus-II on VE.Bus. It talks to brain_zero through Home Assistant's own MQTT broker: local, no cloud, no extra account.

brain_zero is independent of Victron Energy. Victron has no affiliation with this project and does not endorse it.

## What you get

Three devices:

- **Controller:** ESS modes and limits, five charging schedules, the overnight plan, free-power sessions, confirmation of every change, and diagnostics.
- **MultiPlus-II:** AC and DC readings, operating mode, input current limit, stored charge settings and PowerAssist.
- **Battery:** state of charge and voltage, where the firmware forwards them.

Each change reports whether it was confirmed, and writes are never retried automatically. The equalise, restart and redetect buttons stay disabled until you enable them. brain_zero can also announce its sensors through MQTT discovery on its own; this integration adds confirmed controls, schedules, services and diagnostics.

## Requirements

- Home Assistant 2026.10 or later, with the MQTT integration set up.
- brain_zero with MQTT control firmware, connected to the same broker.

## Install

In Home Assistant 2026.11 or later, open **Settings → Marketplace**, search for **brain_zero**, and select the integration from `mjpalmowski/brain_zero-home-assistant`. Select **Install** and restart Home Assistant if prompted.

On Home Assistant 2026.10 with HACS installed, open **HACS**, search for **brain_zero**, select **Download**, and restart Home Assistant.

**By hand:** copy `custom_components/brain_zero` into your Home Assistant `custom_components` folder and restart.

## Set up

Home Assistant finds brain_zero on your network and offers it under **Settings → Devices & services → Discovered**. Confirm it with the **Controller ID** that brain_zero shows under **Settings → Connectivity → MQTT**. You can also add **brain_zero** there by hand.

## More

Commands, traffic limits, services and the charging adapter are described in [custom_components/brain_zero/README.md](custom_components/brain_zero/README.md). The firmware, housing files and the dongle itself live in [mjpalmowski/brain_zero](https://github.com/mjpalmowski/brain_zero).

## Licence

MIT. See [LICENSE](LICENSE).
