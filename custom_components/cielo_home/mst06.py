"""Read-only projection of the wired MRCOOL /web/devices record."""

from math import isfinite


def is_mst06(device):
    return (
        device.get("deviceType") == "THERMOSTAT"
        and device.get("deviceTypeVersion") == "MST06"
        and bool(device.get("deviceId"))
    )


def number(value):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return result if isfinite(result) else None


def readings(device):
    """Keep selected mode separate from current equipment demand."""
    env = device.get("latEnv") or {}
    prefs = device.get("preferences") or {}
    mode = {"0": "off", "1": "heat", "2": "cool", "3": "heat_cool"}.get(
        str(prefs.get("mode"))
    )
    preset = str(prefs.get("activePresetId") or 0)
    settings = prefs.get("manualSettings") or {}
    if preset != "0":
        settings = next(
            (p for p in device.get("presets") or [] if str(p.get("id")) == preset),
            {},
        )

    humidity = number(env.get("humidity"))
    power = prefs.get("equipmentPower")
    aux = prefs.get("auxPower")
    fan = prefs.get("fanRunning")
    status = str(prefs.get("equipmentStatus"))
    action = None
    if aux == "on":
        action = "heating"
    elif power == "on":
        action = {"1": "heating", "2": "cooling"}.get(status)
    elif power == "off" and status == "0":
        if fan == "on":
            action = "fan"
        elif fan == "off":
            action = "off" if mode == "off" else "idle"

    return {
        "temperature": number(env.get("temp")),
        "humidity": humidity if humidity is not None and 0 <= humidity <= 100 else None,
        "mode": mode,
        "target": number(settings.get(f"{mode}SetPoint")) if mode in ("cool", "heat") else None,
        "low": number(settings.get("autoHeatSetPoint")) if mode == "heat_cool" else None,
        "high": number(settings.get("autoCoolSetPoint")) if mode == "heat_cool" else None,
        "action": action,
        "equipment_power": power,
        "equipment_status": prefs.get("equipmentStatus"),
        "equipment_stage": prefs.get("equipmentStage"),
        "fan_running": fan,
        "aux_power": aux,
        "mode_code": prefs.get("mode"),
    }
