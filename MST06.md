# MRCOOL MST06 control preview

This branch adds experimental owner controls to the wired MST06 climate
entity. It is independent of SmartThings. No automations are installed.
The sensor entities remain read-only. The controls have been tested with
offline fixtures and simulated cloud replies. Live writes remain unverified.

The dashboard uses thermostatActions over its existing authenticated
WebSocket. Mode, temperature and fan changes use action IDs 2, 3 and 4.
The dashboard format echoes all four setpoints, status and fan timing.
The controller fetches fresh state before sending and will reject changed
targets or operating modes. It sends once and checks cloud state after
2, 4 and 8 seconds. A timeout does not prove the change failed. Check the
vendor app before trying again. Cloud confirmation does not verify relay state.

* Heat and Cool accept a native target within the reported limits.
* Heat/Cool (auto) requires both targets and the device's minimum separation.
* Mode and setpoint must be changed separately. Off has no target.
* Fan Auto and On are supported where the dashboard reports fan wiring.
* Active holds, presets, timed fans, locks, unknown firmware formats, shared
  devices and auxiliary mode can block requests. Scheduled transitions may
  override manual changes. Use the manufacturer's app in those cases.
* No equipment, threshold, compressor timing, humidity, wiring, schedule
  or installer commands are sent. The thermostat controls equipment staging.

## Verification

Run `python3 -m unittest discover -s tests` with Python 3.11 or newer.
Before testing, compare the Cielo climate entity and sensor values with the
thermostat. Leave existing automations connected to their current entities.
Do not test by cycling modes or forcing the compressor. For the first write,
use a normal planned change and verify it in the manufacturer app.

The upgrade script is only for an existing MST06 read-only installation
with the ClimateEntityFeature(0) fix. It checks the installed file and
backs up the component outside custom_components before replacing files.
It does not restart Home Assistant. To roll back this upgrade, restore
wired.py from that backup and remove only the newly added mst06_control.py,
then check configuration and restart Core at a suitable time.
