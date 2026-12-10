"""Parse advertised color capabilities without treating arbitrary keys as writable."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

RGB = "color_rgb"
TEMPERATURE = "color_temperature"
MODE = "light_mode"
KNOWN_MODES = frozenset({"white", "color", "scene", "music"})


def _descriptor(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def _integer(value: Any) -> int | None:
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,5}", value):
        return int(value)
    return value if type(value) is int else None


@dataclass(frozen=True, slots=True)
class TemperatureRange:
    """The Kelvin range reported by one device."""

    minimum: int
    maximum: int
    step: int

    def snap(self, kelvin: int) -> int:
        """Clamp to the advertised range and round to its nearest valid step."""
        offset = min(max(kelvin, self.minimum), self.maximum) - self.minimum
        steps = min(
            (2 * offset + self.step) // (2 * self.step),
            (self.maximum - self.minimum) // self.step,
        )
        return self.minimum + steps * self.step


def _kelvin_range(feature: Mapping[str, Any]) -> TemperatureRange | None:
    limits = _descriptor(feature.get("dataDesc"))
    if not isinstance(limits, dict) or str(limits.get("unit")).lower() != "k":
        return None

    minimum = _integer(limits.get("range_from"))
    maximum = _integer(limits.get("range_to"))
    step = _integer(limits.get("interval"))
    if (
        minimum is None
        or maximum is None
        or step is None
        or not 0 < minimum < maximum <= 20000
        or not 0 < step <= maximum - minimum
        or (maximum - minimum) % step
    ):
        return None
    return TemperatureRange(minimum, maximum, step)


@dataclass(frozen=True, slots=True)
class ColorState:
    """Validated color state and opt-in eligibility for a bulb."""

    mode: str | None
    advertised_modes: frozenset[str]
    rgb: tuple[int, int, int] | None
    kelvin: int | None
    supports_rgb: bool
    temperature_range: TemperatureRange | None
    scene_features: frozenset[str]

    @property
    def configurable(self) -> bool:
        return self.supports_rgb or self.temperature_range is not None


def parse_color(items: Mapping[str, Mapping[str, Any]]) -> ColorState:
    """Read the reported values and restrict commands to the known writable schema."""
    mode_item = items.get(MODE, {})
    mode = mode_item.get("dataValue")
    modes = _descriptor(mode_item.get("dataDesc"))
    advertised = (
        frozenset(
            mode for mode in modes if isinstance(mode, str) and mode in KNOWN_MODES
        )
        if isinstance(modes, list)
        else frozenset()
    )
    writable_mode = (
        mode_item.get("transportType") == "rw" and mode_item.get("dataType") == "enum"
    )

    rgb_item = items.get(RGB, {})
    rgb_raw = rgb_item.get("dataValue")
    rgb = None
    if isinstance(rgb_raw, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", rgb_raw):
        red, green, blue = bytes.fromhex(rgb_raw[1:])
        rgb = (red, green, blue)

    temperature = items.get(TEMPERATURE, {})
    temperature_range = None
    if (
        writable_mode
        and "white" in advertised
        and (
            temperature.get("transportType") == "rw"
            and temperature.get("dataType") == "num"
        )
    ):
        temperature_range = _kelvin_range(temperature)
    kelvin = _integer(temperature.get("dataValue"))
    if (
        temperature_range is None
        or kelvin is None
        or not (temperature_range.minimum <= kelvin <= temperature_range.maximum)
    ):
        kelvin = None

    return ColorState(
        mode=mode if isinstance(mode, str) and mode in KNOWN_MODES else None,
        advertised_modes=advertised,
        rgb=rgb,
        kelvin=kelvin,
        supports_rgb=bool(
            writable_mode
            and "color" in advertised
            and rgb_item.get("transportType") == "rw"
            and rgb_item.get("dataType") == "char"
        ),
        temperature_range=temperature_range,
        scene_features=frozenset(
            key for key in ("scene", "scene_conf") if key in items
        ),
    )
