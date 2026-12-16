"""Regression tests for transient outage and grouped cloud activity."""

import asyncio
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState, async_call_later
from homeassistant.exceptions import HomeAssistantError
from pyezvizapi.exceptions import HTTPError as SDKHTTPError
from requests import HTTPError, Response

from .conftest import SERIAL, device, make_entry
from .test_home_assistant import setup_entry


def throttle():
    response = Response()
    response.status_code = 429
    response.headers["Retry-After"] = "120"
    error = SDKHTTPError()
    error.__cause__ = HTTPError(response=response)
    return error


async def test_first_snapshot_rate_limit_delays_setup_retry(hass, sdk):
    sdk.get_device_infos.side_effect = [throttle(), {SERIAL: device()}]
    entry = make_entry()
    with (
        patch(
            "custom_components.ezviz_advanced.coordinator.monotonic", return_value=100
        ),
        patch(
            "homeassistant.config_entries.async_call_later", wraps=async_call_later
        ) as schedule_retry,
    ):
        await hass.config_entries.async_add(entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    sdk.get_device_infos.assert_called_once()
    sdk.close_session.assert_called_once()
    schedule_retry.assert_called_once()
    # Core may add a small jitter to the provider delay.
    assert 120 <= schedule_retry.call_args.args[1] < 121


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
