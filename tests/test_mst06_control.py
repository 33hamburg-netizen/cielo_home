"""Offline control checks, without connecting to Home Assistant or Cielo."""

from copy import deepcopy
import importlib
from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

pkg = ModuleType("test_wired")
pkg.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/cielo_home")]
with patch.dict(sys.modules, {"test_wired": pkg}):
    control = importlib.import_module("test_wired.mst06_control")


class TestRequests(unittest.TestCase):
    def setUp(self):
        self.device = {
            "deviceType": "THERMOSTAT", "deviceTypeVersion": "MST06",
            "deviceId": "sample", "macAddress": "000000000000",
            "deviceStatus": 1, "isEquipmentConfigured": 1, "isUpdatingFw": 0,
            "equipmentTest": {"isTestInprogress": 0}, "isFaren": 1,
            "preferences": {
                "isLock": 0, "isPinLock": 0,
                "heatLimit": "45.0:80.0", "coolLimit": "55.0:90.0",
                "heatCoolDelta": "3.0",
            },
        }
        self.prefs = self.device["preferences"]

    def test_ready(self):
        original = deepcopy(self.device)
        control.check_device(self.device)
        self.assertEqual(control.checked_range(self.prefs, 65, 68), (65, 68))
        self.assertEqual(self.device, original)

    def test_not_ready(self):
        for key, value in (
            ("deviceStatus", 0), ("isEquipmentConfigured", 0), ("isUpdatingFw", 1),
            ("deviceTypeVersion", "TE01"), ("deviceId", None), ("isFaren", None),
            ("equipmentTest", {"isTestInprogress": 1}),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                control.check_device({**self.device, key: value})

    def test_lock(self):
        for key in ("isLock", "isPinLock"):
            for val in (1, None):
                with self.assertRaises(ValueError):
                    control.check_device({**self.device, "preferences": {**self.prefs, key: val}})

    def test_limits(self):
        for mode, value in (("heat", 81), ("cool", 54), ("heat", "nan"),
                            ("heat", True), ("cool", None), ("off", 67)):
            with self.assertRaises(ValueError):
                control.checked_target(self.prefs, mode, value)
        for low, high in ((67, 69), (68, 65), (40, 80), (60, 91)):
            with self.assertRaises(ValueError):
                control.checked_range(self.prefs, low, high)

    def test_precision(self):
        self.assertEqual(control.setpoint(self.device, "heat", 67), "67.0")
        with self.assertRaises(ValueError):
            control.setpoint(self.device, "heat", 67.5)
        self.device["isFaren"] = 0
        self.prefs["heatLimit"] = "10:28"
        self.assertEqual(control.setpoint(self.device, "heat", 20.5), "20.5")
        with self.assertRaises(ValueError):
            control.setpoint(self.device, "heat", 20.25)

    def test_layout(self):
        for fw, expected in (("1.0.0,1.0.0", False), ("1.2.5,1.2.1", False),
                             ("1.2.5,1.2.2", True)):
            self.assertEqual(control.supports_accessory({"fwVersion": fw}), expected)
        with self.assertRaises(ValueError):
            control.supports_accessory({})
