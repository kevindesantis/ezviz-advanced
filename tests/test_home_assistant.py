"""Exercise entity, setup, polling, diagnostics and reauth via Home Assistant."""

from types import MappingProxyType
from unittest.mock import call

import pytest
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_USER,
    ConfigEntry,
    ConfigEntryState,
)
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from pyezvizapi.exceptions import (
    EzvizAuthTokenExpired,
    EzvizAuthVerificationCode,
    EzvizLoginError,
)
from requests import ConnectionError

from custom_components.ezviz_advanced.const import (
    CONF_REGION,
    CONF_TOKEN,
    DOMAIN,
    REGIONS,
)
from custom_components.ezviz_advanced.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import ENTRY_DATA, SERIAL, SESSION, device, make_entry

LOGIN = {
    "username": "unit-test@example.invalid",
    "password": "transient-password",
    CONF_REGION: REGIONS[0],
}


async def setup_entry(hass):
    entry = make_entry()
    await hass.config_entries.async_add(entry)
    assert entry.state is ConfigEntryState.LOADED
    await hass.async_block_till_done()
    return entry


async def test_entity_readback_and_external_discovery(hass, sdk):
    entry = await setup_entry(hass)
    [entity] = hass.states.async_entity_ids("light")
    assert hass.states.get(entity).state == STATE_OFF

    async def command(service, **data):
        await hass.services.async_call(
            "light", service, {"entity_id": entity, **data}, blocking=True
        )

    sdk.get_device_infos.return_value = {SERIAL: device(True, 40)}
    await command("turn_on", brightness=102)
    assert sdk.set_device_feature_by_key.call_args_list == [
        call(SERIAL, "test-product", True, "light_switch"),
        call(SERIAL, "test-product", 40, "brightness"),
    ]
    await entry.runtime_data.async_refresh()
    assert hass.states.get(entity).state == STATE_ON
    assert hass.states.get(entity).attributes["brightness"] == 102
    assert hass.states.get(entity).attributes["supported_color_modes"] == ["brightness"]

    sdk.get_device_infos.return_value = {
        SERIAL: device(False),
        "SECOND": device(dimmable=False),
    }
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert len(hass.states.async_entity_ids("light")) == 2
    assert hass.states.get(entity).state == STATE_OFF

    sdk.get_device_infos.return_value = {}
    await entry.runtime_data.async_refresh()
    assert hass.states.get(entity).state == STATE_UNAVAILABLE
    assert await hass.config_entries.async_unload(entry.entry_id)
    for entity_id in hass.states.async_entity_ids("light"):
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    sdk.close_session.assert_called_once()


async def test_recovery_rotated_credentials_and_diagnostics(hass, sdk):
    entry = await setup_entry(hass)
    [entity] = hass.states.async_entity_ids("light")
    sdk.export_token.return_value = dict(SESSION, rf_session_id="rotated-test-refresh")
    sdk.get_device_infos.side_effect = ConnectionError("private URL")
    await entry.runtime_data.async_refresh()
    assert entry.data[CONF_TOKEN]["rf_session_id"] == "rotated-test-refresh"
    assert hass.states.get(entity).state == STATE_OFF
    assert entry.runtime_data.update_interval.total_seconds() == 3
    await entry.runtime_data.async_refresh()
    assert hass.states.get(entity).state == STATE_OFF
    await entry.runtime_data.async_refresh()
    assert hass.states.get(entity).state == STATE_UNAVAILABLE

    sdk.get_device_infos.side_effect = None
    await entry.runtime_data.async_refresh()
    assert hass.states.get(entity).state == STATE_OFF
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["bulbs"]["discovered"] == 1
    assert SERIAL not in str(diagnostics)
    assert "test-refresh" not in str(diagnostics)


async def test_command_error_and_runtime_reauth(hass, sdk):
    entry = await setup_entry(hass)
    [entity] = hass.states.async_entity_ids("light")
    sdk.set_device_feature_by_key.return_value = False
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            "light", "turn_off", {"entity_id": entity}, blocking=True
        )
    assert err.value.translation_key == "command_failed"

    sdk.get_device_infos.side_effect = EzvizAuthTokenExpired("private message")
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert any(
        flow["context"]["source"] == SOURCE_REAUTH
        for flow in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    )


async def test_initial_network_failure_schedules_retry(hass, sdk):
    sdk.get_device_infos.side_effect = ConnectionError("private URL")
    entry = make_entry()
    await hass.config_entries.async_add(entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    sdk.close_session.assert_called_once()


async def test_config_flow_mfa_and_no_password_persistence(hass, sdk):
    sdk.login.side_effect = [EzvizAuthVerificationCode(code_sent=True), SESSION]
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["step_id"] == "mfa"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"code": "001234"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert set(result["data"]) == set(ENTRY_DATA)
    assert "transient-password" not in str(result["data"])
    assert "unit-test@example.invalid" not in str(result["data"])
    assert sdk.login.call_args_list == [
        call(sms_code=None, request_mfa=True),
        call(sms_code="001234", request_mfa=False),
    ]


async def test_signin_rejection_returns_translated_error(hass, sdk):
    sdk.login.side_effect = EzvizLoginError(
        "raw-private-error", reason="incorrect_password"
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=LOGIN
    )
    assert result["errors"] == {"base": "invalid_auth"}
    sdk.close_session.assert_called_once()


async def test_empty_account_discovers_first_bulb_later(hass, sdk):
    sdk.get_device_infos.return_value = {}
    entry = await setup_entry(hass)
    assert not hass.states.async_entity_ids("light")

    sdk.get_device_infos.return_value = {SERIAL: device()}
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert len(hass.states.async_entity_ids("light")) == 1


async def test_reauth_rejects_a_different_account(hass, sdk):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=LOGIN
    )
    await hass.async_block_till_done()
    entry = result["result"]
    original = entry.data[CONF_TOKEN]

    sdk.export_token.return_value = dict(SESSION, user_id="different-account")
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id},
        data=entry.data,
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_account"
    assert entry.data[CONF_TOKEN] == original


async def test_native_group_and_scene_dispatch_to_individual_bulbs(hass, sdk):
    from homeassistant.setup import async_setup_component

    second = "TESTLIGHT200"
    sdk.get_device_infos.return_value = {SERIAL: device(), second: device()}
    await setup_entry(hass)
    first_id, second_id = sorted(hass.states.async_entity_ids("light"))

    group = ConfigEntry(
        domain="group",
        title="Beta lights",
        data={},
        source=SOURCE_USER,
        version=1,
        minor_version=2,
        unique_id=None,
        options={"group_type": "light", "entities": [first_id, second_id]},
        discovery_keys=MappingProxyType({}),
        subentries_data=None,
    )
    await hass.config_entries.async_add(group)
    assert group.state is ConfigEntryState.LOADED
    assert await async_setup_component(hass, "scene", {})
    await hass.async_block_till_done()
    await hass.services.async_call(
        "light",
        "turn_on",
        {"entity_id": "light.beta_lights", "brightness": 128},
        blocking=True,
    )
    sdk.set_device_feature_by_key.assert_has_calls(
        [
            call(SERIAL, "test-product", 50, "brightness"),
            call(second, "test-product", 50, "brightness"),
        ],
        any_order=True,
    )

    sdk.set_device_feature_by_key.reset_mock()
    await hass.services.async_call(
        "scene",
        "apply",
        {"entities": {first_id: {"state": "on", "brightness": 51}}},
        blocking=True,
    )
    assert sdk.set_device_feature_by_key.call_args_list == [
        call(SERIAL, "test-product", True, "light_switch"),
        call(SERIAL, "test-product", 20, "brightness"),
    ]


async def test_old_client_cannot_replace_new_reauth_credentials(hass, sdk):
    entry = await setup_entry(hass)
    reauthenticated = dict(SESSION, session_id="new-login", rf_session_id="new-refresh")
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_TOKEN: reauthenticated}
    )
    sdk.export_token.return_value = dict(SESSION, rf_session_id="old-client-rotated")
    await entry.runtime_data.async_refresh()
    assert entry.data[CONF_TOKEN] == reauthenticated


async def test_home_assistant_brightness_edges(hass, sdk):
    await setup_entry(hass)
    [entity] = hass.states.async_entity_ids("light")
    for value, cloud_value in [(1, 1), (255, 100)]:
        await hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": entity, "brightness": value},
            blocking=True,
        )
        assert sdk.set_device_feature_by_key.call_args_list[-1] == call(
            SERIAL, "test-product", cloud_value, "brightness"
        )
    sdk.set_device_feature_by_key.reset_mock()
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": entity, "brightness": 0}, blocking=True
    )
    sdk.set_device_feature_by_key.assert_called_once_with(
        SERIAL, "test-product", False, "light_switch"
    )


async def test_official_registry_identifiers_do_not_collide(hass, sdk):
    from homeassistant.helpers import device_registry, entity_registry

    official = ConfigEntry(
        domain="ezviz",
        title="Official account fixture",
        data={},
        source="ignore",
        version=1,
        minor_version=1,
        options=None,
        unique_id=None,
        discovery_keys=MappingProxyType({}),
        subentries_data=None,
    )
    await hass.config_entries.async_add(official)
    devices = device_registry.async_get(hass)
    entities = entity_registry.async_get(hass)
    official_device = devices.async_get_or_create(
        config_entry_id=official.entry_id, identifiers={("ezviz", SERIAL)}
    )
    official_entity = entities.async_get_or_create(
        "light", "ezviz", SERIAL, config_entry=official, device_id=official_device.id
    )

    advanced = await setup_entry(hass)
    advanced_device = devices.async_get_device_by_identifier(
        (DOMAIN, SERIAL), advanced.entry_id
    )
    advanced_id = entities.async_get_entity_id("light", DOMAIN, SERIAL)
    assert advanced_device is not None
    assert advanced_device.id != official_device.id
    assert advanced_device.config_entry_id == advanced.entry_id
    assert advanced_id is not None and advanced_id != official_entity.entity_id
    assert (
        entities.async_get(official_entity.entity_id).config_entry_id
        == official.entry_id
    )
