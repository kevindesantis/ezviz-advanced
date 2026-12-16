"""Diagnostic summaries built from an allowlist of parsed fields."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntry

from . import EzvizConfigEntry
from .api import Bulb
from .const import DOMAIN, UPDATE_INTERVAL
from .coordinator import EzvizCoordinator


def _bulb_report(coordinator: EzvizCoordinator, bulb: Bulb) -> dict[str, object]:
    limits = bulb.color.temperature_range
    return {
        "online": bulb.online,
        "power": bulb.power,
        "brightness_percent": bulb.brightness,
        "color_enabled": coordinator.color_enabled(bulb.serial),
        "observed_mode": bulb.color.mode,
        "advertised_modes": sorted(bulb.color.advertised_modes),
        "rgb_writable": bulb.color.supports_rgb,
        "rgb_value": list(bulb.color.rgb) if bulb.color.rgb is not None else None,
        "white_temperature_kelvin": bulb.color.kelvin,
        "white_temperature_range": (
            {"minimum": limits.minimum, "maximum": limits.maximum, "step": limits.step}
            if limits
            else None
        ),
        "effect_features_observed": sorted(bulb.color.scene_features),
        "last_command": coordinator.last_commands.get(bulb.serial),
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EzvizConfigEntry
) -> dict[str, object]:
    """Return account health and anonymous bulb reports."""
    coordinator = entry.runtime_data
    bulbs = coordinator.data.values()
    return {
        "transport": "cloud_polling",
        "poll_interval_seconds": int(UPDATE_INTERVAL.total_seconds()),
        "last_update_success": coordinator.last_update_success,
        "consecutive_transient_failures": coordinator.transient_failures,
        "cloud_retry_delay_seconds": round(coordinator.retry_delay, 1),
        "bulbs": {
            "discovered": len(bulbs),
            "online": sum(bulb.online for bulb in bulbs),
            "brightness_feature": sum(bulb.dimmable for bulb in bulbs),
            "temperature_feature_observed": sum(
                bulb.reports_temperature for bulb in bulbs
            ),
        },
        "reports": [_bulb_report(coordinator, bulb) for bulb in bulbs],
    }


async def async_get_device_diagnostics(
    hass: HomeAssistant,
    entry: EzvizConfigEntry,
    device: DeviceEntry,
) -> dict[str, object]:
    """Report one device without including its registry identifiers."""
    coordinator = entry.runtime_data
    for domain, serial in device.identifiers:
        if domain == DOMAIN and (bulb := coordinator.data.get(serial)) is not None:
            return {
                "last_update_success": coordinator.last_update_success,
                "consecutive_transient_failures": coordinator.transient_failures,
                "cloud_retry_delay_seconds": round(coordinator.retry_delay, 1),
                "bulb": _bulb_report(coordinator, bulb),
            }
    return {"bulb_found": False}
