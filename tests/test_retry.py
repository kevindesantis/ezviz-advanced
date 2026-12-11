"""Regression tests for transient outage and grouped cloud activity."""

import asyncio
from unittest.mock import patch

import pytest
from homeassistant.exceptions import HomeAssistantError
from pyezvizapi.exceptions import HTTPError as SDKHTTPError
from requests import HTTPError, Response

from .conftest import SERIAL, device
from .test_home_assistant import setup_entry


def throttle():
    response = Response()
    response.status_code = 429
    response.headers["Retry-After"] = "120"
    error = SDKHTTPError()
    error.__cause__ = HTTPError(response=response)
    return error


async def test_rate_limit_blocks_reads_and_group_writes_until_expiry(hass, sdk):
    sdk.get_device_infos.return_value = {SERIAL: device(), "SECOND": device()}
    entry = await setup_entry(hass)
    coordinator = entry.runtime_data
    sdk.set_device_feature_by_key.side_effect = throttle()
    with (
        patch(
            "custom_components.ezviz_advanced.coordinator.monotonic", return_value=100
        ) as clock,
        pytest.raises(HomeAssistantError),
    ):
        try:
            await coordinator.async_set_light(SERIAL, True)
        finally:
            assert coordinator.retry_delay == 120
            with pytest.raises(HomeAssistantError) as err:
                await coordinator.async_set_light("SECOND", True)
            assert err.value.translation_key == "cloud_cooldown"
            await coordinator.async_refresh()
            assert sdk.get_device_infos.call_count == 1
            assert sdk.set_device_feature_by_key.call_count == 1
            clock.return_value = 221
            await coordinator.async_refresh()
            assert sdk.get_device_infos.call_count == 2


async def test_burst_of_commands_schedules_one_account_readback(hass, sdk):
    sdk.get_device_infos.return_value = {SERIAL: device(), "SECOND": device()}
    entry = await setup_entry(hass)
    coordinator = entry.runtime_data
    updated = asyncio.Event()
    remove_listener = coordinator.async_add_listener(updated.set)
    try:
        sdk.get_device_infos.return_value = {
            SERIAL: device(True),
            "SECOND": device(True),
        }
        await asyncio.gather(
            coordinator.async_set_light(SERIAL, True),
            coordinator.async_set_light("SECOND", True),
        )
        assert sdk.get_device_infos.call_count == 1
        await asyncio.wait_for(updated.wait(), timeout=3)
        assert sdk.get_device_infos.call_count == 2
        assert sdk.set_device_feature_by_key.call_count == 2
    finally:
        remove_listener()
