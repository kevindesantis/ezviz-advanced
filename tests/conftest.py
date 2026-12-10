"""Shared fixtures using the real Home Assistant test harness."""

import json
from pathlib import Path
from types import MappingProxyType
from unittest.mock import Mock, patch

import pytest
from homeassistant import loader
from homeassistant.bootstrap import async_load_base_functionality
from homeassistant.config_entries import (
    SOURCE_USER,
    ConfigEntries,
    ConfigEntry,
    ConfigEntryState,
)
from homeassistant.core import HomeAssistant

from custom_components.ezviz_advanced.const import (
    CONF_INSTALLATION_ID,
    CONF_REGION,
    CONF_TOKEN,
    DOMAIN,
    REGIONS,
)

SESSION = {
    "api_url": REGIONS[0],
    "session_id": "test-session",
    "rf_session_id": "test-refresh",
    "user_id": "test-user-id",
}
INSTALLATION = "a" * 32
ENTRY_DATA = {
    CONF_INSTALLATION_ID: INSTALLATION,
    CONF_REGION: REGIONS[0],
    CONF_TOKEN: SESSION,
}
SERIAL = "TESTLIGHT100"


def device(
    power=False, brightness=50, *, connected=1, category="lighting", dimmable=True
):
    """Build a sanitized fixture shaped like a pyEzvizApi device row."""
    items = [{"itemKey": "light_switch", "dataValue": power}]
    if dimmable:
        items.append({"itemKey": "brightness", "dataValue": brightness})
    return {
        "deviceInfos": {
            "deviceCategory": category,
            "name": "Test LB1",
            "status": connected,
            "version": "test-firmware",
        },
        "FEATURE": {
            "featureJson": json.dumps(
                {"productId": "test-product", "featureItemDtos": items}
            )
        },
    }


@pytest.fixture
async def hass(tmp_path):
    """Run a real Home Assistant instance with an isolated config directory."""
    (tmp_path / "custom_components").symlink_to(
        Path(__file__).resolve().parents[1] / "custom_components",
        target_is_directory=True,
    )
    instance = HomeAssistant(str(tmp_path))
    instance.config.skip_pip = True
    instance.config_entries = ConfigEntries(instance, {})
    loader.async_setup(instance)
    assert await async_load_base_functionality(instance)
    await instance.async_start()
    try:
        yield instance
    finally:
        for entry in instance.config_entries.async_entries(DOMAIN):
            if entry.state is ConfigEntryState.LOADED:
                await instance.config_entries.async_unload(entry.entry_id)
        await instance.async_stop(force=True)


def make_entry():
    """Create a saved account entry without doing a live login."""
    return ConfigEntry(
        domain=DOMAIN,
        title="Test account",
        data=ENTRY_DATA,
        source=SOURCE_USER,
        version=1,
        minor_version=1,
        options=None,
        unique_id=None,
        discovery_keys=MappingProxyType({}),
        subentries_data=None,
    )


@pytest.fixture
def sdk():
    """Inject a cloud dependency with only the public SDK methods used here."""
    client = Mock(
        spec=[
            "get_device_infos",
            "export_token",
            "set_device_feature_by_key",
            "close_session",
            "login",
        ]
    )
    client.get_device_infos.return_value = {SERIAL: device()}
    client.export_token.return_value = dict(SESSION)
    client.set_device_feature_by_key.return_value = True
    with (
        patch("custom_components.ezviz_advanced.api.EzvizClient", return_value=client),
        patch(
            "custom_components.ezviz_advanced.config_flow.EzvizClient",
            return_value=client,
        ),
    ):
        yield client
