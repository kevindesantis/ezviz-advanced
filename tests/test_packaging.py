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
    assert metadata.homeassistant == "2026.12.0"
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


def test_official_ezviz_uses_the_same_sdk_and_a_separate_domain():
    from homeassistant import components

    official = json.loads(
        (Path(components.__file__).parent / "ezviz" / "manifest.json").read_text()
    )
    advanced = json.loads((COMPONENT / "manifest.json").read_text())
    assert official["domain"] == "ezviz"
    assert advanced["domain"] == DOMAIN
    assert official["requirements"] == advanced["requirements"]


async def test_marketplace_detects_integration_and_can_select_beta(tmp_path):
    from types import SimpleNamespace

    from homeassistant.components.marketplace.repositories.integration import (
        IntegrationRepository,
    )

    marketplace = SimpleNamespace(core=SimpleNamespace(config_path=str(tmp_path)))
    repository = IntegrationRepository(marketplace, "kevindesantis/ezviz-advanced")
    component_dir = f"custom_components/{DOMAIN}"
    repository.tree = [SimpleNamespace(path=component_dir, type="tree")]
    repository.treefiles = [
        component_dir,
        f"{component_dir}/manifest.json",
        "hacs.json",
    ]
    assert repository.try_resolve_content()
    assert repository.content.path.remote == component_dir

    repository.data.default_branch = "main"
    repository.data.prerelease = "v0.1.0-beta.1"
    assert repository.version_to_install() == "main"
    repository.data.show_beta = True
    repository.data.published_tags = [repository.data.prerelease]
    repository.data.selected_tag = repository.data.prerelease
    assert repository.version_to_install() == "v0.1.0-beta.1"
