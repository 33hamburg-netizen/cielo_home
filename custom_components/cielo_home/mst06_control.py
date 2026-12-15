"""Validate MST06 requests against fresh device data without modifying settings."""

from hashlib import sha256

from .mst06 import is_mst06, number


# Empty by default. The local installer can bind an owner-confirmed historical
# record to one device and one test start. Never send a test completion command.
CONFIRMED_HISTORY = ""


def confirmed_history(device, now):
    """Require a specific acknowledgement and evidence of later operation."""
    test = device.get("equipmentTest")
    if not CONFIRMED_HISTORY or not isinstance(test, dict) or not isinstance(now, int):
        return False
    started = test.get("testStartedAt")
    prefs = device.get("preferences") or {}
    mode = prefs.get("modeTimestamp")
    status = prefs.get("equipmentStatusTimestamp")
    report = prefs.get("timestamp")
    if not all(type(v) is int for v in (started, mode, status, report)):
        return False
    # These are conservative local checks, not a vendor-defined test timeout.
    if not (0 < started < min(mode, status) and max(mode, status) <= report <= now + 300):
        return False
    if now - started < 7 * 86400:
        return False
    record = f"{device['deviceId']}:{started}".encode()
    return sha256(record).hexdigest() == CONFIRMED_HISTORY


def check_device(device, now=None):
    """Reject missing or unsafe state before constructing any command."""
    prefs = device.get("preferences") or {}
    test = device.get("equipmentTest") or {}
    if not is_mst06(device) or not device.get("macAddress"):
        raise ValueError("Missing MST06 identity")
    for field, expected in (
        ("deviceStatus", "1"), ("isEquipmentConfigured", "1"), ("isUpdatingFw", "0")
    ):
        if str(device.get(field)) != expected:
            raise ValueError(f"Thermostat not ready: check {field}")
    flag = str(test.get("isTestInprogress")) if isinstance(test, dict) else ""
    if flag == "1":
        if not confirmed_history(device, now):
            raise ValueError("Cielo reports an equipment test in progress. No command sent.")
    elif flag != "0":
        raise ValueError("Equipment test status unavailable. No command sent.")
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


MODES = ("off", "heat", "cool", "heat_cool")
FANS = {"auto": 2, "on": 1}


def available_modes(device):
    kind = str((device.get("equipmentSettings") or {}).get("equipmentType"))
    return {"1": MODES, "2": MODES[:2], "3": ("off", "cool"),
            "4": MODES, "5": MODES}.get(kind, ("off",))


def fan_available(device):
    wires = str((device.get("equipmentSettings") or {}).get("selectedWires", ""))
    slots = wires.strip("[]").split(",")
    return len(slots) >= 8 and any(slots[i].strip() == "1" for i in (3, 7))


def _integer(value):
    if not str(value).isascii() or not str(value).isdigit():
        raise ValueError("Incomplete thermostat status")
    return int(value)


def build_action(device, user_id, timestamp, kind, value):
    """Build one dashboard operating message. Never include installer settings."""
    check_device(device, timestamp)
    if not user_id or str(device.get("isSharedDevice")) != "0" or device.get("ownerId") not in (None, "", "-1"):
        raise ValueError("Use an owner account for thermostat controls")
    prefs = device["preferences"]
    if any(_integer(prefs.get(k)) for k in ("activePresetId", "holdSettingsActive")):
        raise ValueError("Active preset or hold: use the vendor app")
    mode = _integer(prefs.get("mode"))
    allowed = available_modes(device)
    if mode >= len(MODES) or MODES[mode] not in allowed or len(allowed) == 1:
        raise ValueError("Unsupported equipment or operating mode")
    manual = prefs.get("manualSettings") or {}
    targets = [setpoint(device, side, manual.get(key)) for side, key in (
        ("heat", "heatSetPoint"), ("cool", "coolSetPoint"),
        ("heat", "autoHeatSetPoint"), ("cool", "autoCoolSetPoint"),
    )]
    fan = _integer(prefs.get("fan"))
    if fan not in (0, 1, 2):
        raise ValueError("Timed fan active or fan state unknown")
    if kind == "mode" and value in allowed:
        mode = MODES.index(value)
        action_id = 2
    elif kind == "target" and mode in (1, 2):
        # The dashboard sends the edited Fahrenheit target as an integer,
        # leaving the other three cloud setpoints in decimal notation.
        edited = setpoint(device, MODES[mode], value)
        targets[mode - 1] = edited.removesuffix(".0") if str(device["isFaren"]) == "1" else edited
        action_id = 3
    elif kind == "range" and mode == 3:
        low, high = value
        targets[2:] = [setpoint(device, "heat", low), setpoint(device, "cool", high)]
        action_id = 3
    elif kind == "fan" and value in FANS and fan_available(device):
        fan = FANS[value]
        action_id = 4
    else:
        raise ValueError("Unsupported request in current thermostat mode")
    if mode == 3:
        checked_range(prefs, *targets[2:])
    fields = ["S", 0, mode, *targets, fan,
              _integer(prefs.get("customFanDuration")), _integer(prefs.get("fanTimerDuration")),
              0, _integer(prefs.get("holdTimeHours")), _integer(prefs.get("equipmentStatus")),
              0, 0, 0, action_id]
    if supports_accessory(device):
        fields.extend([_integer(prefs.get("humidity")), 0])
    return {
        "action": "thermostatActions", "deviceTypeVersion": "MST06",
        "user_id": user_id, "mac_address": device["macAddress"],
        "connection_source": _integer(device.get("connectionSource")),
        "application_version": "1.6.1", "action_string": ",".join(map(str, fields)) + ",",
        "mid": "WEB", "ts": timestamp,
    }


def matches(state, kind, value):
    if kind == "range":
        return (state.get("low"), state.get("high")) == tuple(value)
    return state.get(kind) == value
