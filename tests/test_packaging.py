"""Validate the custom repository metadata and translation parity."""

import json
from pathlib import Path

from homeassistant.components.marketplace.repositories.base import RepositoryManifest
from homeassistant.components.marketplace.repositories.integration import (
    _check_loadable_manifest,
)

from custom_components.ezviz_advanced.const import DOMAIN

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / DOMAIN


def test_marketplace_reads_repository_and_component_manifests():
    metadata = RepositoryManifest.from_dict(
        json.loads((ROOT / "hacs.json").read_text())
    )
    assert metadata.name == "EZVIZ Advanced"
    assert metadata.homeassistant == "2026.12.1"
    assert not metadata.content_in_root
    _check_loadable_manifest(COMPONENT, DOMAIN)


def test_translations_have_matching_message_keys():
    def message_paths(data, parents=()):
        for key, value in data.items():
            path = (*parents, key)
            if isinstance(value, dict):
                yield from message_paths(value, path)
            else:
                assert isinstance(value, str) and value
                yield path

    source = json.loads((COMPONENT / "strings.json").read_text())
    english = json.loads((COMPONENT / "translations/en.json").read_text())
    italian = json.loads((COMPONENT / "translations/it.json").read_text())
    assert english == source
    assert set(message_paths(italian)) == set(message_paths(source))
