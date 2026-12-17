"""Coordinate account polling, commands and session refresh."""

from __future__ import annotations

import asyncio
import logging
from asyncio import Lock
from collections.abc import Callable
from dataclasses import dataclass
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


@dataclass(slots=True)
class _Level:
    value: int
    done: asyncio.Future[bool]


@dataclass(frozen=True, slots=True)
class _Target:
    power: bool
    brightness: int | None
    rgb: tuple[int, int, int] | None
    kelvin: int | None

    def matches(self, bulb: Bulb) -> bool:
        if bulb.power is not self.power:
            return False
        if self.brightness is not None and bulb.brightness != self.brightness:
            return False
        if self.rgb is not None:
            return bulb.color.mode == "color" and bulb.color.rgb == self.rgb
        if self.kelvin is not None:
            return bulb.color.mode == "white" and bulb.color.kelvin == self.kelvin
        return True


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
            always_update=True,
        )
        self.entry = entry
        self.cloud = cloud
        self._operations = Lock()
        self._bulb_locks: dict[str, Lock] = {}
        self._levels: dict[str, _Level] = {}
        self._active = 0
        self._closing = False
        self._reauth = False
        self._targets: dict[str, _Target] = {}
        self.verification: dict[str, str] = {}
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
        # A read already in flight cannot verify a later command.
        expected = self._targets.copy()
        try:
            snapshot = await self._async_call(self.cloud.snapshot)
        except AUTH_ERRORS:
            raise ConfigEntryAuthFailed from None
        except (*CLOUD_ERRORS, KeyError, TypeError, ValueError):
            raise UpdateFailed("Unable to read EZVIZ bulb inventory") from None

        for serial, target in expected.items():
            if self._targets.get(serial) is not target:
                continue
            bulb = snapshot.get(serial)
            if bulb and bulb.online and target.matches(bulb):
                self.verification[serial] = "matched"
                del self._targets[serial]
            else:
                self.verification[serial] = "unconfirmed"
        return snapshot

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
        """Collapse queued slider steps, preserving off/color command boundaries."""
        if self._closing:
            raise HomeAssistantError("EZVIZ is unloading")
        level = None
        if (
            on
            and brightness is not None
            and 1 <= brightness <= 100
            and rgb is None
            and kelvin is None
        ):
            pending = self._levels.get(serial)
            if pending is not None:
                pending.value = brightness
                if not await asyncio.shield(pending.done):
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="command_failed"
                    )
                return
            level = _Level(brightness, asyncio.get_running_loop().create_future())
            self._levels[serial] = level
        else:
            self._levels.pop(serial, None)

        self._active += 1
        success = False
        refresh = False
        try:
            async with self._bulb_locks.setdefault(serial, Lock()):
                if level is not None:
                    await asyncio.sleep(0.075)
                    if self._levels.get(serial) is level:
                        del self._levels[serial]
                    brightness = level.value
                if self._closing:
                    raise HomeAssistantError("EZVIZ is unloading")
                refresh = True
                await self._write_light(serial, on, brightness, rgb, kelvin)
                success = True
        finally:
            if level is not None:
                if self._levels.get(serial) is level:
                    del self._levels[serial]
                level.done.set_result(success)
            self._active -= 1
            if not self._active:
                reauth, self._reauth = self._reauth, False
                if refresh and not self._closing and not reauth:
                    await self.async_request_refresh()

    async def _write_light(
        self,
        serial: str,
        on: bool,
        brightness: int | None,
        rgb: tuple[int, int, int] | None,
        kelvin: int | None,
    ) -> None:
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
        self._targets.pop(serial, None)
        self.verification[serial] = "sending"
        self.async_update_listeners()
        try:
            args = (bulb, on, brightness, rgb, kelvin)
            if kelvin is not None or rgb is not None:
                # Yield the account lock after power so the other bulbs can start.
                await self._async_call(self.cloud.set_light, *args, "power")
                if self._closing:
                    raise HomeAssistantError("EZVIZ is unloading")
                await self._async_call(self.cloud.set_light, *args, "settings")
            else:
                await self._async_call(self.cloud.set_light, *args)
        except AUTH_ERRORS:
            report["outcome"] = "authentication_required"
            if not self._reauth:
                self._reauth = True
                self.entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="reauth_required"
            ) from None
        except (*CLOUD_ERRORS, ValueError):
            report["outcome"] = "incomplete"
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="command_failed"
            ) from None
        except (Exception, asyncio.CancelledError):
            report["outcome"] = "incomplete"
            raise
        finally:
            if report["outcome"] != "pending":
                self.verification[serial] = "failed"
                self.async_update_listeners()
        report["outcome"] = "acknowledged"
        limits = bulb.color.temperature_range
        if kelvin is not None and limits is not None:
            kelvin = limits.snap(kelvin)
        self._targets[serial] = _Target(on, brightness, rgb, kelvin)
        self.verification[serial] = "pending"
        self.async_update_listeners()

    async def async_close(self) -> None:
        """Wait for active work before disposing of the client."""
        self._closing = True
        async with self._operations:
            await self.hass.async_add_executor_job(self.cloud.close)
