"""Share a single refresh across MST06 devices and platforms."""

import asyncio
import logging
from datetime import timedelta

from aiohttp import ClientError

from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature, HVACAction, HVACMode
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator

from .const import DOMAIN
from .mst06 import is_mst06, number, readings
from .mst06_control import available_modes, build_action, fan_available, matches


def snapshot(devices):
    result = {}
    for device in devices:
        if not is_mst06(device):
            continue
        prefs = device.get("preferences") or {}
        result[device["deviceId"]] = {
            "modes": available_modes(device),
            "fan": {"0": "auto", "1": "on", "2": "auto"}.get(str(prefs.get("fan"))),
            "can_fan": fan_available(device),
            "heat_limits": prefs.get("heatLimit"),
            "cool_limits": prefs.get("coolLimit"),
            "name": device.get("deviceName") or "MRCOOL MST06",
            "online": str(device.get("deviceStatus")) == "1",
            "unit": {"1": UnitOfTemperature.FAHRENHEIT, "0": UnitOfTemperature.CELSIUS}.get(
                str(device.get("isFaren"))
            ),
            **readings(device),
        }
    return result


def coordinator_for(hass, entry, api, initial):
    async def refresh():
        return snapshot(await api.async_get_thermostats())

    coordinator = DataUpdateCoordinator(
        hass,
        logging.getLogger(__name__),
        name="Cielo MST06",
        config_entry=entry,
        update_method=refresh,
        update_interval=timedelta(minutes=1),
        always_update=False,
    )
    coordinator.mst06_api = api
    coordinator.async_set_updated_data(initial)
    return coordinator


class WiredEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, key, field):
        super().__init__(coordinator)
        self.key = key
        self.field = field
        self._attr_unique_id = f"mst06_{key}_{field}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"mst06_{key}")},
            name=self.record["name"],
            manufacturer="MRCOOL",
            model="MST06",
        )

    @property
    def record(self):
        return self.coordinator.data.get(self.key, {})

    @property
    def available(self):
        return super().available and bool(self.record.get("online") and self.record.get("unit"))


class WiredSensor(WiredEntity, SensorEntity):
    def __init__(self, coordinator, key, field):
        super().__init__(coordinator, key, field)
        self._attr_name = field.replace("_", " ").capitalize()
        if field in ("temperature", "target_temperature", "humidity"):
            self._attr_device_class = (
                SensorDeviceClass.HUMIDITY if field == "humidity" else SensorDeviceClass.TEMPERATURE
            )
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_unit_of_measurement(self):
        if self.field == "humidity":
            return PERCENTAGE
        if self.field in ("temperature", "target_temperature"):
            return self.record.get("unit")
        return None

    @property
    def native_value(self):
        return self.record.get("target" if self.field == "target_temperature" else self.field)


class WiredClimate(WiredEntity, ClimateEntity):
    """MST06 dashboard controls with cloud readback and no command queue."""

    _attr_name = None
    _attr_supported_features = ClimateEntityFeature(0)
    _enable_turn_on_off_backwards_compatibility = False

    def __init__(self, coordinator, key):
        super().__init__(coordinator, key, "climate")
        self._busy = False
        self._update_values()

    def _update_values(self):
        data = self.record
        self._attr_hvac_mode = HVACMode(data["mode"]) if data.get("mode") else None
        self._attr_hvac_action = HVACAction(data["action"]) if data.get("action") else None
        self._attr_current_humidity = data.get("humidity")
        self._attr_hvac_modes = [HVACMode(m) for m in data["modes"]]
        features = ClimateEntityFeature(0)
        mode = data["mode"]
        if mode in ("heat", "cool"):
            features |= ClimateEntityFeature.TARGET_TEMPERATURE
        elif mode == "heat_cool":
            features |= ClimateEntityFeature.TARGET_TEMPERATURE_RANGE
        self._attr_fan_modes = ["auto", "on"] if data["can_fan"] else []
        self._attr_fan_mode = data["fan"]
        if self._attr_fan_modes:
            features |= ClimateEntityFeature.FAN_MODE
        self._attr_supported_features = features
        self._attr_target_temperature_step = 1 if data["unit"] == UnitOfTemperature.FAHRENHEIT else 0.5
        sides = [mode] if mode in ("heat", "cool") else ["heat", "cool"]
        limits = [str(data[side + "_limits"]).split(":") for side in sides]
        if all(len(pair) == 2 and all(number(v) is not None for v in pair) for pair in limits):
            self._attr_min_temp = min(float(pair[0]) for pair in limits)
            self._attr_max_temp = max(float(pair[1]) for pair in limits)
        prefix = "_attr_native_" if hasattr(ClimateEntity, "native_temperature_unit") else "_attr_"
        for attr, field in (
            ("temperature_unit", "unit"),
            ("current_temperature", "temperature"),
            ("target_temperature", "target"),
            ("target_temperature_low", "low"),
            ("target_temperature_high", "high"),
        ):
            setattr(self, prefix + attr, data.get(field))
        self._attr_extra_state_attributes = {
            k: data.get(k) for k in (
                "mode_code", "equipment_power", "equipment_status", "equipment_stage",
                "fan_running", "aux_power", "target", "low", "high",
            )
        }

    @callback
    def _handle_coordinator_update(self):
        if self.record:
            self._update_values()
        super()._handle_coordinator_update()

    async def async_set_hvac_mode(self, hvac_mode):
        await self._command("mode", hvac_mode)

    async def async_set_fan_mode(self, fan_mode):
        await self._command("fan", fan_mode)

    async def async_set_temperature(self, **kwargs):
        if kwargs.get("hvac_mode") not in (None, self.record["mode"]):
            raise HomeAssistantError("Change mode separately and wait for confirmation")
        low, high = kwargs.get("target_temp_low"), kwargs.get("target_temp_high")
        target = kwargs.get("temperature")
        if low is not None and high is not None and target is None:
            await self._command("range", (low, high))
        elif target is not None and low is None and high is None:
            await self._command("target", target)
        else:
            raise HomeAssistantError("Supply one setpoint or both automatic targets")

    async def _command(self, kind, value):
        if self._busy or not self.available:
            raise HomeAssistantError("Thermostat busy or offline")
        self._busy = True
        try:
            async with asyncio.timeout(45):
                await self._send_and_confirm(kind, value)
        except (ValueError, KeyError, TypeError) as err:
            raise HomeAssistantError(f"MST06 request rejected: {err}") from err
        except (TimeoutError, ClientError, OSError, RuntimeError) as err:
            raise HomeAssistantError("MST06 request unconfirmed. Check the thermostat.") from err
        finally:
            self._busy = False

    async def _send_and_confirm(self, kind, value):
        api = self.coordinator.mst06_api
        previous = self.record
        devices = await api.async_get_thermostats()
        devices_for_key = [d for d in devices if is_mst06(d) and d["deviceId"] == self.key]
        if len(devices_for_key) != 1:
            raise HomeAssistantError("Thermostat unavailable or ambiguous")
        device = devices_for_key[0]
        fresh = snapshot(devices)
        current = fresh[self.key]
        self.coordinator.async_set_updated_data(fresh)
        if any(previous.get(k) != current.get(k) for k in ("mode", "unit", "target", "low", "high", "fan")):
            raise HomeAssistantError("Thermostat changed. Review updated readings first.")
        message = build_action(device, api._user_id, api.get_ts(), kind, value)
        if matches(current, kind, value):
            return
        socket = getattr(api, "_websocket", None)
        if socket is None or socket.closed or not api._is_running or api._reconnect_now:
            raise HomeAssistantError("Cielo disconnected. No command queued.")
        # Do not pass a thermostat message through the IR retry queue.
        await socket.send_json(message)
        for delay in (2, 4, 8):
            await asyncio.sleep(delay)
            latest = snapshot(await api.async_get_thermostats())
            self.coordinator.async_set_updated_data(latest)
            state = latest.get(self.key, {})
            if state.get("online") and state.get("unit") == current["unit"] and matches(state, kind, value):
                if kind == "mode" or state["mode"] == current["mode"]:
                    return
        raise HomeAssistantError("Cielo did not confirm the change. Check the thermostat before retrying.")
