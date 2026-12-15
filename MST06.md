# MRCOOL MST06 read-only preview

Only THERMOSTAT records with deviceTypeVersion MST06 and a deviceId use
this path. The integration reads /web/devices once per minute per account
with a wired thermostat. IR controls and appliance metadata remain separate.
No thermostat commands, installer settings, thresholds or wiring are written.

The climate entity shows selected mode, humidity, temperature and action.
Separate sensors expose those measurements, equipment power and target.
In heat/cool range mode inspect low and high on the climate entity.
The single target is unknown in range mode and off. Offline devices and
devices missing from a refresh become unavailable.

Mode 1 (heat), status 0 with power and fan off (idle), Fahrenheit readings
and manual heat setpoint were checked against a real device and HA.
Mode 0/2/3 (off/cool/automatic), active status 1/2 (heat/cool), presets
and Celsius still require field confirmation. The climate attributes include
raw mode and equipment codes for comparison. Do not use this preview as
an automation input until the relevant states are verified.

Run offline checks with Python 3.11 or newer using
`python3 -m unittest discover -s tests`. For live verification compare
the new Cielo entities with the vendor display during normal operation.
Keep existing integrations and automations in place. Do not post raw
diagnostics, which may include credentials, PINs and identifying details.
