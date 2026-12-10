"""Expose account aggregates without instance identifiers or responses."""

from homeassistant.core import HomeAssistant

from . import EzvizConfigEntry
from .const import UPDATE_INTERVAL


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EzvizConfigEntry
) -> dict[str, object]:
    """Return only counts and polling health."""
    coordinator = entry.runtime_data
    bulbs = coordinator.data.values()
    return {
        "transport": "cloud_polling",
        "poll_interval_seconds": int(UPDATE_INTERVAL.total_seconds()),
        "last_update_success": coordinator.last_update_success,
        "bulbs": {
            "discovered": len(bulbs),
            "online": sum(bulb.online for bulb in bulbs),
            "brightness_feature": sum(bulb.dimmable for bulb in bulbs),
            "temperature_feature_observed": sum(
                bulb.reports_temperature for bulb in bulbs
            ),
        },
    }
