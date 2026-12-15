"""Offline MST06 regression tests. No account, HA instance or network needed."""

import importlib.util
from pathlib import Path
import unittest

MODULE = Path(__file__).resolve().parents[1] / "custom_components/cielo_home/mst06.py"
spec = importlib.util.spec_from_file_location("mst06", MODULE)
mst06 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mst06)


class TestMST06(unittest.TestCase):
    def setUp(self):
        self.prefs = {
            "mode": 1, "activePresetId": 0, "equipmentPower": "off",
            "equipmentStatus": 0, "lastEquipmentStatus": 1, "fanRunning": "off",
            "humidity": "45",
            "manualSettings": {
                "heatSetPoint": "68.5", "coolSetPoint": "75.0",
                "autoHeatSetPoint": "66", "autoCoolSetPoint": "77",
            },
        }
        self.device = {
            "deviceType": "THERMOSTAT", "deviceTypeVersion": "MST06",
            "deviceId": "example", "latEnv": {"temp": 68, "humidity": 50},
            "preferences": self.prefs,
        }

    def test_discovery(self):
        self.assertTrue(mst06.is_mst06(self.device))
        for override in ({"deviceTypeVersion": "TE01"}, {"deviceType": "IR"}, {"deviceId": ""}):
            self.assertFalse(mst06.is_mst06({**self.device, **override}))

    def test_heat_idle(self):
        r = mst06.readings(self.device)
        self.assertEqual((r["temperature"], r["humidity"], r["target"]), (68, 50, 68.5))
        self.assertEqual((r["mode"], r["action"]), ("heat", "idle"))

    def test_auto_range(self):
        self.prefs.update(mode="3", equipmentPower="on", equipmentStatus=2)
        r = mst06.readings(self.device)
        self.assertEqual((r["target"], r["low"], r["high"]), (None, 66, 77))
        self.assertEqual(r["action"], "cooling")

    def test_preset(self):
        self.prefs.update(mode=2, activePresetId=4)
        self.assertIsNone(mst06.readings(self.device)["target"])
        self.device["presets"] = [{"id": "4", "coolSetPoint": "78"}]
        self.assertEqual(mst06.readings(self.device)["target"], 78)

    def test_unknown(self):
        self.prefs.update(mode=99, equipmentStatus=99)
        self.device["latEnv"] = {"temp": "nan", "humidity": 110}
        r = mst06.readings(self.device)
        for field in ("temperature", "humidity", "mode", "action", "target"):
            self.assertIsNone(r[field])

    def test_equipment(self):
        self.prefs.update(mode=0, fanRunning="on")
        self.assertEqual(mst06.readings(self.device)["action"], "fan")
        self.prefs.update(fanRunning="off")
        self.assertEqual(mst06.readings(self.device)["action"], "off")
        self.prefs.update(mode=1, equipmentPower="on", equipmentStatus=1)
        self.assertEqual(mst06.readings(self.device)["action"], "heating")
