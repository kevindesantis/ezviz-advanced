"""Home Assistant light entities for discovered EZVIZ bulbs."""

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import EzvizConfigEntry
from .api import Bulb
from .const import DOMAIN
from .coordinator import EzvizCoordinator

# The coordinator orders commands by bulb and serializes the shared session.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EzvizConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add existing bulbs and discover new bulbs on subsequent polls."""
    coordinator = entry.runtime_data
    serials: set[str] = set()

    @callback
    def add_new_bulbs() -> None:
        if not coordinator.last_update_success:
            return
        new_bulbs = coordinator.data.keys() - serials
        serials.update(new_bulbs)
        async_add_entities(
            [
                EzvizBulbEntity(coordinator, coordinator.data[serial])
                for serial in sorted(new_bulbs)
            ]
        )

    entry.async_on_unload(coordinator.async_add_listener(add_new_bulbs))
    add_new_bulbs()


class EzvizBulbEntity(CoordinatorEntity[EzvizCoordinator], LightEntity):
    """An individual EZVIZ cloud light."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, coordinator: EzvizCoordinator, bulb: Bulb) -> None:
        super().__init__(coordinator, context=bulb.serial)
        self._serial = bulb.serial
        self._attr_unique_id = bulb.serial
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, bulb.serial)},
            manufacturer="EZVIZ",
            name=bulb.name,
            sw_version=bulb.firmware,
        )
        self._initial_mode = ColorMode.BRIGHTNESS if bulb.dimmable else ColorMode.ONOFF

    @property
    def _bulb(self) -> Bulb | None:
        return self.coordinator.data.get(self._serial)

    @property
    def available(self) -> bool:
        bulb = self._bulb
        return super().available and bulb is not None and bulb.online

    @property
    def extra_state_attributes(self) -> dict[str, str]:
        """Last command verification, separate from the cloud-reported state."""
        result = self.coordinator.verification.get(self._serial, "none")
        return {"ezviz_last_command": result}

    @property
    def is_on(self) -> bool | None:
        bulb = self._bulb
        return bulb.power if bulb is not None else None

    @property
    def color_mode(self) -> ColorMode:
        bulb = self._bulb
        modes = self.supported_color_modes
        if bulb is None:
            return ColorMode.UNKNOWN
        if modes == {ColorMode.ONOFF} or modes == {ColorMode.BRIGHTNESS}:
            return next(iter(modes))
        active = {"color": ColorMode.RGB, "white": ColorMode.COLOR_TEMP}.get(
            bulb.color.mode
        )
        return active if active in modes else ColorMode.UNKNOWN

    @property
    def supported_color_modes(self) -> set[ColorMode]:
        bulb = self._bulb
        if bulb is None:
            return {self._initial_mode}
        modes = set()
        if self.coordinator.color_enabled(self._serial):
            if bulb.color.supports_rgb:
                modes.add(ColorMode.RGB)
            if bulb.color.temperature_range is not None:
                modes.add(ColorMode.COLOR_TEMP)
        return modes or {ColorMode.BRIGHTNESS if bulb.dimmable else ColorMode.ONOFF}

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        bulb = self._bulb
        return bulb.color.rgb if bulb and self.color_mode == ColorMode.RGB else None

    @property
    def color_temp_kelvin(self) -> int | None:
        bulb = self._bulb
        return (
            bulb.color.kelvin
            if bulb and self.color_mode == ColorMode.COLOR_TEMP
            else None
        )

    @property
    def min_color_temp_kelvin(self) -> int:
        bulb = self._bulb
        bounds = bulb.color.temperature_range if bulb else None
        return bounds.minimum if bounds else super().min_color_temp_kelvin

    @property
    def max_color_temp_kelvin(self) -> int:
        bulb = self._bulb
        bounds = bulb.color.temperature_range if bulb else None
        return bounds.maximum if bounds else super().max_color_temp_kelvin

    @property
    def brightness(self) -> int | None:
        bulb = self._bulb
        if bulb is None or bulb.brightness is None:
            return None
        return round(bulb.brightness * 255 / 100)

    async def async_turn_on(self, **kwargs: Any) -> None:
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        percent = None if brightness is None else max(1, round(brightness * 100 / 255))
        await self.coordinator.async_set_light(
            self._serial,
            True,
            percent,
            rgb=kwargs.get(ATTR_RGB_COLOR),
            kelvin=kwargs.get(ATTR_COLOR_TEMP_KELVIN),
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_light(self._serial, False)
