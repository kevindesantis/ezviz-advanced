"""Coordinate account polling, commands and session refresh."""

from __future__ import annotations

import logging
from asyncio import Lock
from collections.abc import Callable
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from pyezvizapi.exceptions import (
    EzvizAuthTokenExpired,
    EzvizAuthVerificationCode,
    PyEzvizError,
)
from requests import RequestException

from .api import Bulb, Cloud
from .const import CONF_EXPERIMENTAL_BULBS, CONF_TOKEN, DOMAIN, UPDATE_INTERVAL

if TYPE_CHECKING:
    from . import EzvizConfigEntry

_LOGGER = logging.getLogger(__name__)
AUTH_ERRORS = (EzvizAuthTokenExpired, EzvizAuthVerificationCode)
CLOUD_ERRORS = (PyEzvizError, RequestException, OSError)


class EzvizCoordinator(DataUpdateCoordinator[dict[str, Bulb]]):
    """Poll once for the whole account, including newly added bulbs."""

    def __init__(
        self, hass: HomeAssistant, entry: EzvizConfigEntry, cloud: Cloud
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
            always_update=False,
        )
        self.entry = entry
        self.cloud = cloud
        self._operations = Lock()
        self._persisted_token = dict(entry.data[CONF_TOKEN])
        self.last_commands: dict[str, dict[str, str | list[str]]] = {}

    async def _async_call[T](self, operation: Callable[..., T], *args: object) -> T:
        async with self._operations:
            try:
                return await self.hass.async_add_executor_job(operation, *args)
            finally:
                # A request may rotate credentials and then fail for another reason.
                try:
                    token = await self.hass.async_add_executor_job(
                        self.cloud.credentials
                    )
                except PyEzvizError:
                    pass
                else:
                    # A reauthentication flow may have saved a newer session.
                    if (
                        token != self._persisted_token
                        and self.entry.data[CONF_TOKEN] == self._persisted_token
                    ):
                        self.hass.config_entries.async_update_entry(
                            self.entry, data={**self.entry.data, CONF_TOKEN: token}
                        )
                        self._persisted_token = token

    async def _async_update_data(self) -> dict[str, Bulb]:
        try:
            return await self._async_call(self.cloud.snapshot)
        except AUTH_ERRORS:
            raise ConfigEntryAuthFailed from None
        except (*CLOUD_ERRORS, KeyError, TypeError, ValueError):
            raise UpdateFailed("Unable to read EZVIZ bulb inventory") from None

    def color_enabled(self, serial: str) -> bool:
        """Whether the account administrator opted this bulb into color commands."""
        return serial in self.entry.options.get(CONF_EXPERIMENTAL_BULBS, ())

    async def async_set_light(
        self,
        serial: str,
        on: bool,
        brightness: int | None = None,
        *,
        rgb: tuple[int, int, int] | None = None,
        kelvin: int | None = None,
    ) -> None:
        """Write a command and request cloud readback, including partial failures."""
        bulb = self.data.get(serial)
        if not self.last_update_success or bulb is None or not bulb.online:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="unavailable"
            )
        if (rgb is not None or kelvin is not None) and not self.color_enabled(serial):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="experimental_disabled"
            )
        attributes = ["power"]
        if brightness is not None:
            attributes.append("brightness")
        if rgb is not None:
            attributes.append("rgb")
        if kelvin is not None:
            attributes.append("white_temperature")
        report: dict[str, str | list[str]] = {
            "requested": attributes,
            "outcome": "pending",
        }
        self.last_commands[serial] = report
        try:
            await self._async_call(
                self.cloud.set_light, bulb, on, brightness, rgb, kelvin
            )
        except AUTH_ERRORS:
            report["outcome"] = "authentication_required"
            self.entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="reauth_required"
            ) from None
        except (*CLOUD_ERRORS, ValueError):
            report["outcome"] = "incomplete"
            await self.async_request_refresh()
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="command_failed"
            ) from None
        report["outcome"] = "acknowledged"
        await self.async_request_refresh()

    async def async_close(self) -> None:
        """Wait for active work before disposing of the client."""
        async with self._operations:
            await self.hass.async_add_executor_job(self.cloud.close)
