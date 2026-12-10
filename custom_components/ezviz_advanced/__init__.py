"""Set up EZVIZ Advanced for Home Assistant."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from pyezvizapi.exceptions import PyEzvizError

from .api import Cloud
from .const import CONF_INSTALLATION_ID, CONF_TOKEN
from .coordinator import EzvizCoordinator

type EzvizConfigEntry = ConfigEntry[EzvizCoordinator]
PLATFORMS = (Platform.LIGHT,)


async def async_setup_entry(hass: HomeAssistant, entry: EzvizConfigEntry) -> bool:
    """Connect to the account and set up its bulb entities."""
    try:
        cloud = await hass.async_add_executor_job(
            Cloud, entry.data[CONF_TOKEN], entry.data[CONF_INSTALLATION_ID]
        )
    except KeyError, PyEzvizError:
        raise ConfigEntryAuthFailed from None

    coordinator = EzvizCoordinator(hass, entry, cloud)
    try:
        await coordinator.async_config_entry_first_refresh()
        entry.runtime_data = coordinator
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except BaseException:
        await coordinator.async_close()
        raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EzvizConfigEntry) -> bool:
    """Unload platforms and close the account client."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.async_close()
    return True
