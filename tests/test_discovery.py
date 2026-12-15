"""Exercise the real discovery methods with a fake HTTP transport."""

import importlib
from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import AsyncMock, MagicMock, patch


def load_api():
    package = ModuleType("cielo_test")
    package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/cielo_home")]
    modules = {name: MagicMock() for name in (
        "aiohttp", "homeassistant.config_entries", "homeassistant.core",
        "homeassistant.components.climate",
    )}
    with patch.dict(sys.modules, {"cielo_test": package, **modules}):
        return importlib.import_module("cielo_test.cielohome")


class TestDiscovery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.module = load_api()
        self.api = self.module.CieloHome(None, None)
        self.api._last_x_api_key = "example"
        self.api.async_get_thermostat_info = AsyncMock(return_value=[{"applianceId": 42}])
        self.wired = {"deviceType": "THERMOSTAT", "deviceTypeVersion": "MST06", "deviceId": "a"}

    async def discover(self, devices):
        session = self.module.ClientSession.return_value.__aenter__.return_value
        session.get = MagicMock()
        response = session.get.return_value.__aenter__.return_value
        response.status = 200
        response.json = AsyncMock(return_value={
            "status": 200, "message": "SUCCESS", "data": {"listDevices": devices}
        })
        return await self.api.async_get_devices()

    async def test_wired_only(self):
        self.assertEqual(await self.discover([self.wired]), [self.wired])
        self.api.async_get_thermostat_info.assert_not_awaited()

    async def test_mixed(self):
        devices = await self.discover([
            self.wired, {"applianceId": 42}, {"applianceId": 42}, {"applianceId": 0}, {}
        ])
        self.api.async_get_thermostat_info.assert_awaited_once_with("42")
        self.assertEqual(len(devices), 3)
        self.assertNotIn("appliance", devices[0])
        for device in devices[1:]:
            self.assertEqual(device["appliance"]["applianceId"], 42)
