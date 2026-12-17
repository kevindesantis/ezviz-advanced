"""Synchronous adapter for the public pyEzvizApi cloud methods."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from threading import Lock
from typing import Any

from pyezvizapi.client import EzvizClient
from pyezvizapi.constants import DeviceCatagories
from pyezvizapi.exceptions import PyEzvizError

from .color import MODE, RGB, TEMPERATURE, ColorState, parse_color
from .const import HTTP_TIMEOUT

TOKEN_FIELDS = (
    "api_url",
    "session_id",
    "rf_session_id",
    "feature_code",
    "hardware_code",
    "push_profile",
    "user_id",
)


@dataclass(frozen=True, slots=True)
class Bulb:
    """The subset of a bulb's state used by the integration."""

    serial: str
    product_id: str | int
    name: str
    firmware: str | None
    online: bool
    power: bool | None
    brightness: int | None
    dimmable: bool
    reports_temperature: bool
    color: ColorState


def _binary(value: Any) -> bool | None:
    if type(value) not in (str, int, bool):
        return None
    if value in ("1", 1, "true", "True"):
        return True
    if value in ("0", 0, "false", "False"):
        return False
    return None


def _percentage(value: Any) -> int | None:
    if type(value) is str and value.isascii() and value.isdecimal() and len(value) <= 3:
        value = int(value)
    return value if type(value) is int and 0 <= value <= 100 else None


def _parse_bulb(serial: str, device: Mapping[str, Any]) -> Bulb | None:
    info = device.get("deviceInfos")
    feature = device.get("FEATURE")
    if (
        not isinstance(info, Mapping)
        or info.get("deviceCategory") != DeviceCatagories.LIGHTING.value
        or not isinstance(feature, Mapping)
    ):
        return None

    try:
        payload = json.loads(feature.get("featureJson", ""))
    except (ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    product_id = payload.get("productId")
    items = payload.get("featureItemDtos")
    if (
        not isinstance(items, list)
        or type(product_id) not in (str, int)
        or not product_id
    ):
        return None

    feature_items = {
        row["itemKey"]: row
        for row in items
        if isinstance(row, dict) and isinstance(row.get("itemKey"), str)
    }
    features = {key: item.get("dataValue") for key, item in feature_items.items()}
    if "light_switch" not in features:
        return None

    name = info.get("name")
    firmware = info.get("version")
    return Bulb(
        serial=serial,
        product_id=product_id,
        name=name if isinstance(name, str) and name.strip() else "EZVIZ",
        firmware=firmware if isinstance(firmware, str) else None,
        online=_binary(info.get("status")) is True,
        power=_binary(features["light_switch"]),
        brightness=_percentage(features.get("brightness")),
        dimmable="brightness" in features,
        reports_temperature=TEMPERATURE in features,
        color=parse_color(feature_items),
    )


def session_credentials(client: EzvizClient) -> dict[str, str]:
    """Project the SDK token onto fields used by cloud HTTP authentication."""
    token = client.export_token()
    result = {
        key: token[key]
        for key in TOKEN_FIELDS
        if isinstance(token.get(key), str) and token[key]
    }
    if not {"api_url", "session_id", "rf_session_id"} <= result.keys():
        raise PyEzvizError("Incomplete EZVIZ session")
    return result


class Cloud:
    """Own a single requests session and serialize executor operations."""

    def __init__(self, token: dict[str, str], installation_id: str) -> None:
        self._client = EzvizClient(
            token=dict(token), feature_code=installation_id, timeout=HTTP_TIMEOUT
        )
        self._lock = Lock()
        self._closed = False

    def snapshot(self) -> dict[str, Bulb]:
        """Read a fresh inventory without loading camera status or media."""
        with self._lock:
            self._assert_open()
            devices = self._client.get_device_infos()
            if not isinstance(devices, Mapping):
                raise PyEzvizError("Unexpected EZVIZ device inventory")
            return {
                serial: bulb
                for serial, device in devices.items()
                if isinstance(serial, str) and serial and isinstance(device, Mapping)
                if (bulb := _parse_bulb(serial, device)) is not None
            }

    def set_light(
        self,
        bulb: Bulb,
        on: bool,
        brightness: int | None,
        rgb: tuple[int, int, int] | None = None,
        kelvin: int | None = None,
        phase: str = "all",
    ) -> None:
        """Apply validated settings in order without changing unsolicited attributes."""
        with self._lock:
            self._assert_open()
            writes: list[tuple[str, bool | str | int]] = [("light_switch", on)]
            if brightness is not None:
                if not on or not bulb.dimmable or not 1 <= brightness <= 100:
                    raise ValueError("Brightness is not supported for this command")
                writes.append(("brightness", brightness))

            if rgb is not None:
                if (
                    not on
                    or kelvin is not None
                    or not bulb.color.supports_rgb
                    or (
                        len(rgb) != 3
                        or any(
                            type(channel) is not int or not 0 <= channel <= 255
                            for channel in rgb
                        )
                    )
                ):
                    raise ValueError("RGB is not supported for this command")
                writes.extend(((RGB, "#" + bytes(rgb).hex().upper()), (MODE, "color")))
            elif kelvin is not None:
                limits = bulb.color.temperature_range
                if not on or limits is None or type(kelvin) is not int:
                    raise ValueError(
                        "White temperature is not supported for this command"
                    )
                writes.extend(((TEMPERATURE, limits.snap(kelvin)), (MODE, "white")))

            # Validate the whole command before sending even the power write.
            if phase == "power":
                writes = writes[:1]
            elif phase == "settings":
                writes = writes[1:]
            elif phase != "all":
                raise ValueError("Invalid command phase")
            for key, value in writes:
                if not self._client.set_device_feature_by_key(
                    bulb.serial, bulb.product_id, value, key
                ):
                    raise PyEzvizError(f"EZVIZ rejected the {key} command")

    def credentials(self) -> dict[str, str]:
        """Read the current credentials after the SDK may have refreshed them."""
        with self._lock:
            return session_credentials(self._client)

    def close(self) -> None:
        """Close the local HTTP session without revoking cloud credentials."""
        with self._lock:
            self._closed = True
            self._client.close_session()

    def _assert_open(self) -> None:
        if self._closed:
            raise PyEzvizError("EZVIZ connection has closed")
