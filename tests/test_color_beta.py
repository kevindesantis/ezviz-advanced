"""Exercise the opt-in RGB and Kelvin contract on synthetic bulb responses."""

import json
from unittest.mock import call

import pytest
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry, entity_registry

from custom_components.ezviz_advanced.api import Cloud
from custom_components.ezviz_advanced.const import CONF_COLOR_DISABLED_BULBS, DOMAIN
from custom_components.ezviz_advanced.diagnostics import (
    async_get_config_entry_diagnostics,
    async_get_device_diagnostics,
)

from .conftest import INSTALLATION, SERIAL, SESSION, device
from .test_home_assistant import setup_entry

SECOND = "TESTLIGHT200"


def color_device(
    mode="white", *, rgb="#2468AC", kelvin=4100, unit="k", transport="rw", power=True
):
    """Model the observed descriptor types using invented test values."""
    row = device(power=power, brightness=47)
    payload = json.loads(row["FEATURE"]["featureJson"])
    payload["featureItemDtos"].extend(
        [
            {
                "itemKey": "light_mode",
                "dataValue": mode,
                "transportType": "rw",
                "dataType": "enum",
                "dataDesc": json.dumps(["color", "white", "scene", "music"]),
            },
            {
                "itemKey": "color_rgb",
                "dataValue": rgb,
                "dataType": "char",
                "transportType": transport,
            },
            {
                "itemKey": "color_temperature",
                "dataValue": kelvin,
                "dataType": "num",
                "transportType": transport,
                "dataDesc": json.dumps(
                    {
                        "range_from": 2800,
                        "range_to": 6500,
                        "interval": 10,
                        "unit": unit,
                    }
                ),
            },
            {"itemKey": "scene", "dataValue": {"name": "private scene title"}},
            {"itemKey": "scene_conf", "dataValue": [{"name": "private preset"}]},
        ]
    )
    row["FEATURE"]["featureJson"] = json.dumps(payload)
    return row


def test_backend_color_writes_and_brightness_independence(sdk):
    sdk.get_device_infos.return_value = {SERIAL: color_device()}
    cloud = Cloud(SESSION, INSTALLATION)
    bulb = cloud.snapshot()[SERIAL]
    cloud.set_light(bulb, True, None, rgb=(4, 125, 255))
    assert sdk.set_device_feature_by_key.call_args_list == [
        call(SERIAL, "test-product", True, "light_switch"),
        call(SERIAL, "test-product", "#047DFF", "color_rgb"),
        call(SERIAL, "test-product", "color", "light_mode"),
    ]
    sdk.set_device_feature_by_key.reset_mock()
    cloud.set_light(bulb, True, 27, kelvin=4106)
    assert sdk.set_device_feature_by_key.call_args_list == [
        call(SERIAL, "test-product", True, "light_switch"),
        call(SERIAL, "test-product", 27, "brightness"),
        call(SERIAL, "test-product", 4110, "color_temperature"),
        call(SERIAL, "test-product", "white", "light_mode"),
    ]


@pytest.mark.parametrize(
    ("kwargs", "rgb_supported", "temp_supported"),
    [({"unit": "%"}, True, False), ({"transport": "r"}, False, False)],
)
def test_unknown_capability_is_not_writable(sdk, kwargs, rgb_supported, temp_supported):
    sdk.get_device_infos.return_value = {SERIAL: color_device(**kwargs)}
    cloud = Cloud(SESSION, INSTALLATION)
    bulb = cloud.snapshot()[SERIAL]
    assert bulb.color.supports_rgb is rgb_supported
    assert (bulb.color.temperature_range is not None) is temp_supported
    with pytest.raises(ValueError, match="temperature"):
        cloud.set_light(bulb, True, None, kelvin=4100)
    sdk.set_device_feature_by_key.assert_not_called()


async def _disable_color(hass, entry, selected):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_COLOR_DISABLED_BULBS: selected}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_native_rgb_hs_kelvin_and_cloud_readback(hass, sdk):
    sdk.get_device_infos.return_value = {SERIAL: color_device(), SECOND: color_device()}
    entry = await setup_entry(hass)
    registry = entity_registry.async_get(hass)
    first_id = registry.async_get_entity_id("light", DOMAIN, SERIAL)
    second_id = registry.async_get_entity_id("light", DOMAIN, SECOND)
    saved_credentials = dict(entry.data)
    legacy_options = {"experimental_bulbs": [SERIAL]}
    hass.config_entries.async_update_entry(entry, options=legacy_options)
    assert hass.states.get(second_id).attributes["supported_color_modes"] == [
        "color_temp",
        "rgb",
    ]
    assert hass.states.get(first_id).attributes["supported_color_modes"] == [
        "color_temp",
        "rgb",
    ]

    await _disable_color(hass, entry, [SECOND])
    assert entry.data == saved_credentials
    assert entry.options["experimental_bulbs"] == [SERIAL]
    assert registry.async_get_entity_id("light", DOMAIN, SERIAL) == first_id
    first = hass.states.get(first_id)
    assert first.attributes["supported_color_modes"] == ["color_temp", "rgb"]
    assert first.attributes["min_color_temp_kelvin"] == 2800
    assert first.attributes["max_color_temp_kelvin"] == 6500
    assert first.attributes["color_mode"] == "color_temp"
    assert hass.states.get(second_id).attributes["supported_color_modes"] == [
        "brightness"
    ]

    async def turn_on(**data):
        await hass.services.async_call(
            "light", "turn_on", {"entity_id": first_id, **data}, blocking=True
        )

    sdk.get_device_infos.return_value[SERIAL] = color_device("color", rgb="#80FF80")
    await turn_on(hs_color=(120, 50))
    assert sdk.set_device_feature_by_key.call_args_list[-2:] == [
        call(SERIAL, "test-product", "#80FF80", "color_rgb"),
        call(SERIAL, "test-product", "color", "light_mode"),
    ]
    await entry.runtime_data.async_refresh()
    assert hass.states.get(first_id).attributes["rgb_color"] == (128, 255, 128)
    sdk.set_device_feature_by_key.reset_mock()

    await turn_on(color_temp_kelvin=3996)
    assert sdk.set_device_feature_by_key.call_args_list[-2:] == [
        call(SERIAL, "test-product", 4000, "color_temperature"),
        call(SERIAL, "test-product", "white", "light_mode"),
    ]
    assert hass.states.get(first_id).attributes["color_mode"] == "rgb"

    sdk.get_device_infos.return_value[SERIAL] = color_device("white", kelvin=4000)
    await entry.runtime_data.async_refresh()
    assert hass.states.get(first_id).attributes["color_temp_kelvin"] == 4000

    sdk.set_device_feature_by_key.reset_mock()
    sdk.get_device_infos.return_value[SERIAL] = color_device("scene")
    await entry.runtime_data.async_refresh()
    assert hass.states.get(first_id).attributes["color_mode"] == "unknown"
    assert hass.states.get(first_id).attributes["rgb_color"] is None
    sdk.set_device_feature_by_key.assert_not_called()

    with pytest.raises(HomeAssistantError) as err:
        await entry.runtime_data.async_set_light(SECOND, True, rgb=(1, 2, 3))
    assert err.value.translation_key == "color_disabled"
    await _disable_color(hass, entry, [SERIAL])
    assert hass.states.get(first_id).attributes["supported_color_modes"] == [
        "brightness"
    ]


async def test_anonymous_diagnostics_and_partial_failure(hass, sdk):
    sdk.get_device_infos.return_value = {SERIAL: color_device()}
    entry = await setup_entry(hass)
    sdk.set_device_feature_by_key.side_effect = [True, True, False]
    with pytest.raises(HomeAssistantError):
        await entry.runtime_data.async_set_light(SERIAL, True, rgb=(40, 50, 60))

    registry = device_registry.async_get(hass)
    bulb = registry.async_get_device_by_identifier((DOMAIN, SERIAL), entry.entry_id)
    device_report = await async_get_device_diagnostics(hass, entry, bulb)
    account_report = await async_get_config_entry_diagnostics(hass, entry)
    report = device_report["bulb"]
    assert report == account_report["reports"][0]
    assert report["last_command"] == {
        "outcome": "incomplete",
        "requested": ["power", "rgb"],
    }
    assert report["observed_mode"] == "white"
    assert report["effect_features_observed"] == ["scene", "scene_conf"]
    assert sdk.set_device_feature_by_key.call_count == 3
    for secret in (
        SERIAL,
        "test-product",
        "test-session",
        "test-refresh",
        "Test LB1",
        "test-firmware",
        "private scene title",
        "private preset",
    ):
        assert secret not in json.dumps(account_report)


async def test_native_scene_targets_only_the_selected_bulb(hass, sdk):
    from homeassistant.setup import async_setup_component

    sdk.get_device_infos.return_value = {SERIAL: color_device(), SECOND: color_device()}
    entry = await setup_entry(hass)
    await _disable_color(hass, entry, [SECOND])
    entity_id = entity_registry.async_get(hass).async_get_entity_id(
        "light", DOMAIN, SERIAL
    )
    assert await async_setup_component(hass, "scene", {})
    await hass.async_block_till_done()

    await hass.services.async_call(
        "scene",
        "apply",
        {
            "entities": {
                entity_id: {"state": "on", "color_mode": "rgb", "rgb_color": [1, 2, 3]}
            }
        },
        blocking=True,
    )
    assert sdk.set_device_feature_by_key.call_args_list == [
        call(SERIAL, "test-product", True, "light_switch"),
        call(SERIAL, "test-product", "#010203", "color_rgb"),
        call(SERIAL, "test-product", "color", "light_mode"),
    ]
