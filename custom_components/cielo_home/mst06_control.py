"""Validate MST06 requests against fresh device data without modifying settings."""

from .mst06 import is_mst06, number


def check_device(device):
    """Reject missing or unsafe state before constructing any command."""
    prefs = device.get("preferences") or {}
    test = device.get("equipmentTest") or {}
    if not is_mst06(device) or not device.get("macAddress"):
        raise ValueError("Missing MST06 identity")
    if any(str(device.get(k)) != expected for k, expected in (
        ("deviceStatus", "1"), ("isEquipmentConfigured", "1"), ("isUpdatingFw", "0")
    )) or str(test.get("isTestInprogress")) != "0":
        raise ValueError("Thermostat not ready")
    if any(str(prefs.get(k)) != "0" for k in ("isLock", "isPinLock")):
        raise ValueError("Thermostat locked or lock state unavailable")
    if str(device.get("isFaren")) not in ("0", "1"):
        raise ValueError("Unknown temperature unit")


def checked_target(prefs, mode, value):
    """Apply the active thermostat limits, never clamp or rewrite them."""
    if mode not in ("heat", "cool"):
        raise ValueError("Choose heat or cool for a single target")
    limits = str(prefs.get(mode + "Limit")).split(":")
    if len(limits) != 2:
        raise ValueError("Missing thermostat limits")
    low, high = map(number, limits)
    target = number(value)
    if None in (low, high, target) or not low <= target <= high:
        raise ValueError(f"Target outside {mode} limits")
    return target


def checked_range(prefs, low, high):
    heat = checked_target(prefs, "heat", low)
    cool = checked_target(prefs, "cool", high)
    delta = number(prefs.get("heatCoolDelta"))
    if delta is None or delta <= 0 or cool - heat < delta:
        raise ValueError("Automatic targets violate thermostat minimum separation")
    return heat, cool


def setpoint(device, mode, value):
    """Validate native precision before producing a decimal field."""
    target = checked_target(device["preferences"], mode, value)
    scale = 1 if str(device["isFaren"]) == "1" else 2
    if not (target * scale).is_integer():
        raise ValueError("Use whole degrees Fahrenheit or half degrees Celsius")
    return f"{target:.1f}"


def supports_accessory(device):
    """The dashboard selects its message layout by both firmware revisions."""
    versions = str(device.get("fwVersion")).split(",")
    if len(versions) != 2 or any(
        not all(part.isdigit() for part in v.split(".")) for v in versions
    ):
        raise ValueError("Missing thermostat firmware versions")
    a, b = (int(v.replace(".", "")) for v in versions)
    return a >= 125 and b >= 122
