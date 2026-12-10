"""Exercise the discovery and cloud command contract with synthetic fixtures."""

from unittest.mock import call

import pytest
from pyezvizapi.exceptions import PyEzvizError

from custom_components.ezviz_advanced.api import Cloud, session_credentials

from .conftest import INSTALLATION, SERIAL, SESSION, device


@pytest.mark.parametrize(
    ("power", "brightness", "expected_power", "expected_brightness"),
    [
        ("0", "33", False, 33),
        (1, 100, True, 100),
        (False, 0, False, 0),
        (True, True, True, None),
        ("unknown", -1, None, None),
        (1.0, "101", None, None),
    ],
)
def test_no_coercion_of_unknown_state(
    sdk, power, brightness, expected_power, expected_brightness
):
    sdk.get_device_infos.return_value = {SERIAL: device(power, brightness)}
    bulb = Cloud(SESSION, INSTALLATION).snapshot()[SERIAL]
    assert bulb.power is expected_power
    assert bulb.brightness == expected_brightness


def test_discovery_and_fresh_reads(sdk):
    sdk.get_device_infos.return_value = {
        SERIAL: device(connected=0, dimmable=False),
        "CAMERA": device(category="IPC"),
        "BROKEN": {
            "deviceInfos": {"deviceCategory": "lighting"},
            "FEATURE": {"featureJson": "{"},
        },
    }
    cloud = Cloud(SESSION, INSTALLATION)
    bulbs = cloud.snapshot()
    assert set(bulbs) == {SERIAL}
    assert bulbs[SERIAL].online is False
    assert bulbs[SERIAL].dimmable is False
    sdk.get_device_infos.return_value = {}
    assert cloud.snapshot() == {}


def test_power_and_brightness_contract(sdk):
    cloud = Cloud(SESSION, INSTALLATION)
    bulb = cloud.snapshot()[SERIAL]
    cloud.set_light(bulb, True, 1)
    cloud.set_light(bulb, False, None)
    assert sdk.set_device_feature_by_key.call_args_list == [
        call(SERIAL, "test-product", True, "light_switch"),
        call(SERIAL, "test-product", 1, "brightness"),
        call(SERIAL, "test-product", False, "light_switch"),
    ]


def test_partial_rejection_and_disposal(sdk):
    cloud = Cloud(SESSION, INSTALLATION)
    bulb = cloud.snapshot()[SERIAL]
    sdk.set_device_feature_by_key.side_effect = [True, False]
    with pytest.raises(PyEzvizError, match="brightness"):
        cloud.set_light(bulb, True, 50)
    cloud.close()
    sdk.close_session.assert_called_once()
    with pytest.raises(PyEzvizError, match="closed"):
        cloud.snapshot()


def test_session_projection_ignores_additional_data(sdk):
    sdk.export_token.return_value = dict(
        SESSION, username="private", service_urls={"private": "host"}
    )
    assert session_credentials(sdk) == SESSION
    sdk.export_token.return_value = {"api_url": SESSION["api_url"]}
    with pytest.raises(PyEzvizError, match="Incomplete"):
        session_credentials(sdk)


def test_real_sdk_serializes_light_commands():
    """Keep the pinned SDK in the test path up to the HTTPS transport boundary."""
    import json
    from unittest.mock import patch

    from pyezvizapi.client import EzvizClient
    from pyezvizapi.cloud.endpoints import API_ENDPOINT_IOT_FEATURE

    cloud = Cloud(SESSION, INSTALLATION)
    with (
        patch.object(EzvizClient, "get_device_infos", return_value={SERIAL: device()}),
        patch.object(EzvizClient, "_send_prepared") as send,
    ):
        send.return_value.json.return_value = {"meta": {"code": 200}}
        cloud.set_light(cloud.snapshot()[SERIAL], True, 44)

    power, brightness = [request.args[0] for request in send.call_args_list]
    assert power.method == brightness.method == "PUT"
    assert (
        power.url
        == brightness.url
        == (f"https://{SESSION['api_url']}{API_ENDPOINT_IOT_FEATURE}{SERIAL}/0")
    )
    assert json.loads(power.body) == {
        "itemKey": "light_switch",
        "productId": "test-product",
        "value": True,
    }
    assert json.loads(brightness.body) == {
        "itemKey": "brightness",
        "productId": "test-product",
        "value": 44,
    }
    cloud.close()
