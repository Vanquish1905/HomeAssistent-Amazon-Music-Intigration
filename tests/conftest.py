"""Fixtures."""

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom_components in every test."""
    yield


@pytest.fixture(autouse=True)
def tmp_config_dir(hass, tmp_path):
    """Write custom_sentences into a temp dir, not the shared test config."""
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "configuration.yaml").write_text("")
    yield tmp_path


@pytest.fixture(autouse=True)
async def setup_core(hass):
    """Load the core integration that Assist needs."""
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "homeassistant", {})
    yield
