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

## Equipment test records

The Cielo dashboard build inspected has separate test and normal-control
paths. Its normal message builder does not reference isTestInprogress.
That is not proof that a reported test has ended. This integration blocks
controls on a positive or unknown test flag by default.

Only after independently verifying that no test or service session is active,
the owner may acknowledge one historical record locally. The optional
update-mst06-controls.sh migration targets the first control preview only.
It takes the lowercase SHA-256 digest of the UTF-8 deviceId, a colon and
the decimal testStartedAt in seconds, with no trailing newline. Never publish
the ID, digest or raw response. The installer asks for confirmation and backs
up the component. Restore mst06_control.py from that backup to revoke the
acknowledgement and restart Core to load the original file.

Only the identical record qualifies, with a start at least seven days old
and later mode and equipment timestamps. Seven days is a local precaution,
not a manufacturer timeout. An updated start, unknown state or missing evidence
blocks the request. This cannot detect a new test if the cloud returns an
unchanged stale record. Do not use during testing or servicing. Nothing marks
a test complete or changes equipment settings on the server or device.
