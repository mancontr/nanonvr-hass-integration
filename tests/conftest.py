"""Fixtures for the NanoNVR tests."""

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load custom_components/nanonvr."""
    return


@pytest.fixture(autouse=True)
def no_deprecations(caplog):
    """Fail on deprecated usage: newer Home Assistant versions may raise on it."""
    yield
    reports = [r.getMessage() for r in caplog.records if "deprecated" in r.getMessage()]
    assert not reports, reports
