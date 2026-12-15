"""Run the climate control methods against simulated Home Assistant and Cielo."""

import importlib
from enum import IntFlag
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from test_mst06_control import pkg, sample


class Features(IntFlag):
    TARGET_TEMPERATURE = 1
    TARGET_TEMPERATURE_RANGE = 2
    FAN_MODE = 8


class CoordinatorEntity:
    def __init__(self, coordinator):
        self.coordinator = coordinator

    available = True

    def _handle_coordinator_update(self):
        pass


class HAError(Exception):
    pass


modules = {
    "test_wired": pkg, "test_wired.const": NS(DOMAIN="cielo_home"),
    "homeassistant.core": NS(callback=lambda method: method),
    "homeassistant.components.climate": NS(
        ClimateEntity=type("Climate", (), {"native_temperature_unit": None}),
        ClimateEntityFeature=Features, HVACAction=str, HVACMode=str,
    ),
    "homeassistant.components.sensor": NS(SensorDeviceClass=None, SensorEntity=object, SensorStateClass=None),
    "homeassistant.helpers.device_registry": NS(DeviceInfo=dict),
    "homeassistant.helpers.update_coordinator": NS(CoordinatorEntity=CoordinatorEntity, DataUpdateCoordinator=None),
    "homeassistant.exceptions": NS(HomeAssistantError=HAError),
    "homeassistant.const": NS(PERCENTAGE="%", UnitOfTemperature=NS(FAHRENHEIT="F", CELSIUS="C")),
    "aiohttp": NS(ClientError=OSError),
}
with patch.dict(sys.modules, modules):
    wired = importlib.import_module("test_wired.wired")


class TestTransport(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.socket = NS(closed=False, send_json=AsyncMock())
        self.api = NS(_websocket=self.socket, _is_running=True, _reconnect_now=False,
                      _user_id="owner", get_ts=lambda: 123,
                      async_get_thermostats=AsyncMock(return_value=[sample()]))
        self.co = NS(mst06_api=self.api, data=wired.snapshot([sample()]))
        self.entity = wired.WiredClimate(self.co, "sample")

        def update(data):
            self.co.data = data
            self.entity._handle_coordinator_update()

        self.co.async_set_updated_data = update
        self.enterContext(patch.object(wired.asyncio, "sleep", new=AsyncMock()))

    async def test_confirmed_target(self):
        d = sample()
        d["preferences"]["manualSettings"]["heatSetPoint"] = "68.0"
        self.api.async_get_thermostats.side_effect = [[sample()], [sample()], [d]]
        await self.entity.async_set_temperature(temperature=68)
        self.socket.send_json.assert_awaited_once()
        self.assertEqual(self.entity._attr_native_target_temperature, 68)
        self.assertIn(Features.TARGET_TEMPERATURE, self.entity._attr_supported_features)

    async def test_mode_and_fan(self):
        d = sample()
        d["preferences"]["mode"] = 3
        self.api.async_get_thermostats.side_effect = [[sample()], [d]]
        await self.entity.async_set_hvac_mode("heat_cool")
        self.assertIn(Features.TARGET_TEMPERATURE_RANGE, self.entity._attr_supported_features)
        self.assertNotIn(Features.TARGET_TEMPERATURE, self.entity._attr_supported_features)
        self.assertEqual(self.entity._attr_native_target_temperature_low, 64)
        self.assertEqual(self.entity._attr_native_target_temperature_high, 73)
        self.assertIn(Features.FAN_MODE, self.entity._attr_supported_features)

    async def test_no_retry_or_optimistic_state(self):
        with self.assertRaises(HAError):
            await self.entity.async_set_fan_mode("on")
        self.socket.send_json.assert_awaited_once()
        self.assertEqual(self.entity._attr_fan_mode, "auto")

    async def test_disconnect_stale_or_unchanged(self):
        await self.entity.async_set_temperature(temperature=67)
        self.socket.closed = True
        with self.assertRaises(HAError):
            await self.entity.async_set_temperature(temperature=68)
        self.socket.closed = False
        d = sample()
        d["preferences"]["mode"] = 2
        self.api.async_get_thermostats.return_value = [d]
        with self.assertRaises(HAError):
            await self.entity.async_set_temperature(temperature=68)
        self.socket.send_json.assert_not_awaited()

    async def test_equipment_test_blocks_even_with_old_timestamp(self):
        device = sample()
        self.api.async_get_thermostats.return_value = [device]
        for status, reason in (
            ({"testStartedAt": 1000, "isTestInprogress": 1}, "equipment test in progress"),
            ({}, "test status unavailable"),
            (None, "test status unavailable"),
        ):
            device["equipmentTest"] = status
            with self.assertRaisesRegex(HAError, reason):
                await self.entity.async_set_temperature(temperature=68)
            self.socket.send_json.assert_not_awaited()
