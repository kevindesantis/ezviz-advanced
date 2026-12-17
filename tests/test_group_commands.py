"""Check grouped writes using the synthetic EZVIZ account."""

import asyncio
from unittest.mock import AsyncMock, patch

from .conftest import SERIAL
from .test_color_beta import SECOND, _select_bulbs, color_device
from .test_home_assistant import setup_entry


async def test_power_before_settings(hass, sdk):
    serials = [SERIAL, SECOND]
    sdk.get_device_infos.return_value = {s: color_device(power=False) for s in serials}
    entry = await setup_entry(hass)
    await _select_bulbs(hass, entry, serials)
    coordinator = entry.runtime_data
    read = AsyncMock()
    with patch.object(coordinator, "async_request_refresh", read):
        await asyncio.gather(
            *(coordinator.async_set_light(s, True, 85, kelvin=3000) for s in serials)
        )
        read.assert_awaited_once()
    writes = sdk.set_device_feature_by_key.call_args_list
    assert [c.args[3] for c in writes[:2]] == ["light_switch", "light_switch"]
    for serial in serials:
        assert [c.args[2] for c in writes if c.args[0] == serial] == [
            True,
            85,
            3000,
            "white",
        ]


async def test_slider_respects_power_boundary(hass, sdk):
    sdk.get_device_infos.return_value = {SERIAL: color_device()}
    entry = await setup_entry(hass)
    send = entry.runtime_data.async_set_light
    await asyncio.gather(
        send(SERIAL, True, 10),
        send(SERIAL, True, 20),
        send(SERIAL, False),
        send(SERIAL, True, 55),
    )
    writes = sdk.set_device_feature_by_key.call_args_list
    assert [c.args[2] for c in writes] == [True, 20, False, True, 55]


async def test_readback_and_external_change(hass, sdk):
    inventory = {SERIAL: color_device(power=True)}
    sdk.get_device_infos.return_value = inventory
    entry = await setup_entry(hass)
    hub = entry.runtime_data
    with patch.object(hub, "async_request_refresh", AsyncMock()):
        await hub.async_set_light(SERIAL, False)
    assert hub.verification[SERIAL] == "pending"
    await hub.async_refresh()
    assert hub.verification[SERIAL] == "unconfirmed"
    assert hub.data[SERIAL].power is True
    inventory[SERIAL] = color_device(power=False)
    await hub.async_refresh()
    assert hub.verification[SERIAL] == "matched"
    inventory[SERIAL] = color_device(power=True)
    await hub.async_refresh()
    assert hub.data[SERIAL].power is True
    assert hub.verification[SERIAL] == "matched"


async def test_wrong_brightness_is_not_confirmation(hass, sdk):
    sdk.get_device_infos.return_value = {SERIAL: color_device(power=True)}
    entry = await setup_entry(hass)
    hub = entry.runtime_data
    await hub.async_set_light(SERIAL, True, 85)
    await hub.async_refresh()
    assert hub.verification[SERIAL] == "unconfirmed"
