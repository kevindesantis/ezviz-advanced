"""Coordinate account polling, commands and session refresh."""

from __future__ import annotations

import logging
from asyncio import Lock
from collections.abc import Callable
from datetime import timedelta
from time import monotonic
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from pyezvizapi.exceptions import (
    EzvizAuthTokenExpired,
    EzvizAuthVerificationCode,
    PyEzvizError,
)
from requests import RequestException

from .api import Bulb, Cloud
from .const import CONF_COLOR_DISABLED_BULBS, CONF_TOKEN, DOMAIN, UPDATE_INTERVAL
from .retry import classify_failure

if TYPE_CHECKING:
    from . import EzvizConfigEntry

_LOGGER = logging.getLogger(__name__)
AUTH_ERRORS = (EzvizAuthTokenExpired, EzvizAuthVerificationCode)
CLOUD_ERRORS = (PyEzvizError, RequestException, OSError)


class CloudCooldown(PyEzvizError):
    """The account is still waiting for its provider retry window."""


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
            request_refresh_debouncer=Debouncer(
                hass, _LOGGER, cooldown=0.75, immediate=False
            ),
        )
        self.entry = entry
        self.cloud = cloud
        self._operations = Lock()
        self._persisted_token = dict(entry.data[CONF_TOKEN])
        self.last_poll_success: float | None = None
        self.transient_failures = 0
        self._blocked_until = 0.0
        self.last_commands: dict[str, dict[str, str | list[str]]] = {}

    async def _async_call[T](self, operation: Callable[..., T], *args: object) -> T:
        async with self._operations:
            if self.retry_delay:
                raise CloudCooldown
            try:
                return await self.hass.async_add_executor_job(operation, *args)
            except CLOUD_ERRORS as err:
                self._record_throttle(classify_failure(err)[1])
                raise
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

    @property
    def retry_delay(self) -> float:
        """How long the provider's cooling-off window still lasts."""
        return max(0, self._blocked_until - monotonic())

    def _record_throttle(self, delay: float | None) -> None:
        if delay is not None:
            self._blocked_until = max(self._blocked_until, monotonic() + delay)

    def _cached_or_failed(self, delay: float) -> dict[str, Bulb]:
        # Keep a recent snapshot through brief faults. An offline bulb from a
        # successful poll is still unavailable immediately.
        self.update_interval = timedelta(seconds=min(30, max(1, delay)))
        if (
            self.last_poll_success is not None
            and self.transient_failures <= 2
            and monotonic() - self.last_poll_success <= 90
        ):
            return self.data
        retry_after = min(delay, 30)
        # A failed first refresh discards this coordinator. Give the entry
        # scheduler the remaining cloud cooldown rather than the polling cap.
        if self.last_poll_success is None and (cooldown := self.retry_delay) > 0:
            retry_after = cooldown
        raise UpdateFailed(
            "Unable to read EZVIZ bulb inventory", retry_after=retry_after
        ) from None

    async def _async_update_data(self) -> dict[str, Bulb]:
        if (delay := self.retry_delay) > 0:
            return self._cached_or_failed(delay)
        try:
            snapshot = await self._async_call(self.cloud.snapshot)
        except CloudCooldown:
            return self._cached_or_failed(self.retry_delay)
        except AUTH_ERRORS:
            raise ConfigEntryAuthFailed from None
        except (*CLOUD_ERRORS, KeyError, TypeError, ValueError) as err:
            transient, delay = classify_failure(err)
            if not transient:
                raise UpdateFailed("Unable to read EZVIZ bulb inventory") from None
            self.transient_failures += 1
            return self._cached_or_failed(
                delay or min(30, 3 * 2 ** min(self.transient_failures - 1, 4))
            )

        self.last_poll_success = monotonic()
        self.transient_failures = 0
        self.update_interval = UPDATE_INTERVAL
        return snapshot

    def color_enabled(self, serial: str) -> bool:
        """Whether color controls are enabled for this bulb."""
        return serial not in self.entry.options.get(CONF_COLOR_DISABLED_BULBS, ())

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
                translation_domain=DOMAIN, translation_key="color_disabled"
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
        except CloudCooldown:
            report["outcome"] = "throttled"
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="cloud_cooldown"
            ) from None
        except AUTH_ERRORS:
            report["outcome"] = "authentication_required"
            self.entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="reauth_required"
            ) from None
        except (*CLOUD_ERRORS, ValueError):
            report["outcome"] = "incomplete"
            if not self.retry_delay:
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
