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


def sample():
    return {
        "deviceType": "THERMOSTAT", "deviceTypeVersion": "MST06", "deviceId": "sample",
        "macAddress": "000000000000", "connectionSource": 1, "fwVersion": "1.0.0,1.0.0",
        "isSharedDevice": 0, "deviceStatus": 1, "isEquipmentConfigured": 1, "isUpdatingFw": 0,
        "equipmentTest": {"isTestInprogress": 0}, "isFaren": 1,
        "equipmentSettings": {"equipmentType": 4, "selectedWires": "[1,0,1,1,1,1,1,0,1,0]"},
        "thresholdSettings": {"advancedThresholdSettings": {"compressorMinimumCycleOffTime": 5}},
        "latEnv": {"temp": 67, "humidity": 60},
        "preferences": {
            "mode": 1, "equipmentStatus": 0, "equipmentPower": "off", "fanRunning": "off",
            "isLock": 0, "isPinLock": 0, "activePresetId": 0, "holdSettingsActive": 0,
            "holdTimeHours": 2, "humidity": "45", "customFanDuration": 0,
            "fanTimerDuration": 15, "fan": 2, "heatLimit": "45:90", "coolLimit": "45:90",
            "heatCoolDelta": "2", "manualSettings": {
                "heatSetPoint": "67.0", "coolSetPoint": "75.0",
                "autoHeatSetPoint": "64.0", "autoCoolSetPoint": "73.0",
            },
        },
    }


class TestDashboard(unittest.TestCase):
    def test_message(self):
        d = sample()
        msg = control.build_action(d, "owner", 123, "target", 68)
        self.assertEqual(msg, {
            "action": "thermostatActions", "deviceTypeVersion": "MST06",
            "user_id": "owner", "mac_address": "000000000000", "connection_source": 1,
            "application_version": "1.6.1", "mid": "WEB", "ts": 123,
            "action_string": "S,0,1,68,75.0,64.0,73.0,2,0,15,0,2,0,0,0,0,3,",
        })
        self.assertEqual(d, sample())

    def test_dashboard_fahrenheit_increment(self):
        device = sample()
        device["preferences"]["manualSettings"].update(
            coolSetPoint="74.0", autoCoolSetPoint="72.0"
        )
        msg = control.build_action(device, "owner", 123, "target", 68.0)
        self.assertEqual(msg["action_string"], "S,0,1,68,74.0,64.0,72.0,2,0,15,0,2,0,0,0,0,3,")

    def test_modes_and_fan(self):
        d = sample()
        for i, mode in enumerate(("off", "heat", "cool", "heat_cool")):
            fields = control.build_action(d, "owner", 123, "mode", mode)["action_string"].split(",")
            self.assertEqual((fields[2], fields[16]), (str(i), "2"))
        for name, code in (("on", "1"), ("auto", "2")):
            fields = control.build_action(d, "owner", 123, "fan", name)["action_string"].split(",")
            self.assertEqual((fields[7], fields[16]), (code, "4"))
        d["equipmentSettings"]["selectedWires"] = "[]"
        with self.assertRaises(ValueError):
            control.build_action(d, "owner", 1, "fan", "on")

    def test_auto_and_cool(self):
        d = sample()
        d["preferences"]["mode"] = 2
        msg = control.build_action(d, "owner", 123, "target", 72)
        self.assertEqual(msg["action_string"].split(",")[3:7], ["67.0", "72", "64.0", "73.0"])
        d["preferences"]["mode"] = 3
        d["fwVersion"] = "1.2.5,1.2.2"
        msg = control.build_action(d, "owner", 123, "range", (65, 72))
        self.assertEqual(msg["action_string"], "S,0,3,67.0,75.0,65.0,72.0,2,0,15,0,2,0,0,0,0,3,45,0,")
        with self.assertRaises(ValueError):
            control.build_action(d, "owner", 123, "range", (71, 72))

    def test_blocked(self):
        for k, v in (("activePresetId", 1), ("holdSettingsActive", 2), ("mode", 4),
                     ("fan", 3), ("humidity", "45,0")):
            d = sample()
            d["fwVersion"] = "1.2.5,1.2.2"
            d["preferences"][k] = v
            with self.assertRaises(ValueError):
                control.build_action(d, "owner", 1, "mode", "off")
        for kind in ("equipmentSettings", "thresholdSettings", "aux", "preferences"):
            with self.assertRaises(ValueError):
                control.build_action(sample(), "owner", 1, kind, 0)


class TestHistoricalRecord(unittest.TestCase):
    def setUp(self):
        from hashlib import sha256
        self.d = sample()
        self.d["equipmentTest"] = {"isTestInprogress": 1, "testStartedAt": 1700000000}
        self.d["preferences"].update(modeTimestamp=1701000000,
                                     equipmentStatusTimestamp=1702000000, timestamp=1702001000)
        digest = sha256(b"sample:1700000000").hexdigest()
        self.enterContext(patch.object(control, "CONFIRMED_HISTORY", digest))

    def test_only_operating_message(self):
        before = deepcopy(self.d)
        msg = control.build_action(self.d, "owner", 1702001100, "target", 68)
        self.assertEqual(msg["action"], "thermostatActions")
        self.assertEqual(msg["action_string"].split(",")[3], "68")
        self.assertEqual(self.d, before)

    def test_wrong_record_or_missing_evidence(self):
        for field, value in (("deviceId", "other"), ("testStartedAt", 1700000001),
                             ("testStartedAt", None), ("modeTimestamp", 1699000000),
                             ("equipmentStatusTimestamp", 0), ("timestamp", 1900000000),
                             ("timestamp", None), ("isLock", 1), ("isUpdatingFw", 1)):
            d = deepcopy(self.d)
            target = d if field in d else d["equipmentTest"] if field == "testStartedAt" else d["preferences"]
            target[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                control.build_action(d, "owner", 1702001100, "target", 68)

    def test_recent_record_even_if_acknowledged(self):
        self.d["preferences"].update(modeTimestamp=1700000100,
                                     equipmentStatusTimestamp=1700000200, timestamp=1700000300)
        with self.assertRaises(ValueError):
            control.build_action(self.d, "owner", 1700000400, "target", 68)
