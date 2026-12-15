"""Share a single read-only refresh across MST06 devices and platforms."""

from datetime import timedelta
import logging

from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature, HVACAction, HVACMode
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator

from .const import DOMAIN
from .mst06 import is_mst06, readings


def snapshot(devices):
    result = {}
    for device in devices:
        if not is_mst06(device):
            continue
        result[device["deviceId"]] = {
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
    """Expose telemetry without enabling any IR or thermostat commands."""

    _attr_name = None
    _attr_supported_features = ClimateEntityFeature(0)
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT, HVACMode.COOL, HVACMode.HEAT_COOL]
    _enable_turn_on_off_backwards_compatibility = False

    def __init__(self, coordinator, key):
        super().__init__(coordinator, key, "climate")
        self._update_values()

    def _update_values(self):
        data = self.record
        self._attr_hvac_mode = HVACMode(data["mode"]) if data.get("mode") else None
        self._attr_hvac_action = HVACAction(data["action"]) if data.get("action") else None
        self._attr_current_humidity = data.get("humidity")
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
        raise HomeAssistantError("MST06 mode is read-only")

    async def async_set_temperature(self, **kwargs):
        raise HomeAssistantError("MST06 temperature is read-only")
