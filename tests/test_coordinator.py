"""Tests for the MyTNB coordinator (maintenance window, fallback, and Peak/Off-Peak stats)."""

from __future__ import annotations

from datetime import datetime, timedelta
import importlib
from pathlib import Path
import sys
import types
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

_COMPONENT_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "mytnb"
_PACKAGE = "mytnb_under_test"


class _FakeDataUpdateCoordinator:
    def __class_getitem__(cls, item):
        return cls

    def __init__(self, hass, logger, *, name, config_entry, update_interval) -> None:
        self.hass = hass
        self.config_entry = config_entry
        self.update_interval = update_interval
        self.data = None


class _FakeUpdateFailed(Exception):
    pass


class _FakeConfigEntryAuthFailed(Exception):
    pass


@pytest.fixture
def coordinator_module(monkeypatch):
    stubs = {
        "homeassistant": MagicMock(),
        "homeassistant.components": MagicMock(),
        "homeassistant.components.recorder": MagicMock(),
        "homeassistant.components.recorder.models": MagicMock(),
        "homeassistant.components.recorder.statistics": MagicMock(),
        "homeassistant.config_entries": MagicMock(),
        "homeassistant.const": MagicMock(),
        "homeassistant.core": MagicMock(),
        "homeassistant.exceptions": MagicMock(ConfigEntryAuthFailed=_FakeConfigEntryAuthFailed),
        "homeassistant.helpers": MagicMock(),
        "homeassistant.helpers.update_coordinator": MagicMock(
            DataUpdateCoordinator=_FakeDataUpdateCoordinator,
            UpdateFailed=_FakeUpdateFailed,
        ),
        "homeassistant.util": MagicMock(),
        "homeassistant.util.unit_conversion": MagicMock(),
    }
    for name, module in stubs.items():
        monkeypatch.setitem(sys.modules, name, module)

    package = types.ModuleType(_PACKAGE)
    package.__path__ = [str(_COMPONENT_DIR)]
    monkeypatch.setitem(sys.modules, _PACKAGE, package)
    for submodule in ("api", "const", "coordinator"):
        monkeypatch.delitem(sys.modules, f"{_PACKAGE}.{submodule}", raising=False)

    module = importlib.import_module(f"{_PACKAGE}.coordinator")
    yield module
    for submodule in ("api", "const", "coordinator"):
        sys.modules.pop(f"{_PACKAGE}.{submodule}", None)


@pytest.fixture
def set_now(coordinator_module, monkeypatch):
    def _set(*args: int) -> datetime:
        now = datetime(*args, tzinfo=coordinator_module.TIMEZONE)

        class _FrozenDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                return now.astimezone(tz) if tz else now.replace(tzinfo=None)

        monkeypatch.setattr(coordinator_module, "datetime", _FrozenDatetime)
        return now

    return _set


@pytest.fixture
def fresh_data(coordinator_module):
    return coordinator_module.MyTNBDashboardData(
        user_id="uid-1",
        email="user@example.com",
        display_name="Test User",
        accounts={},
    )


@pytest.fixture
def coordinator(coordinator_module, fresh_data):
    client = SimpleNamespace(async_get_all_data=AsyncMock(return_value=fresh_data))
    entry = SimpleNamespace(options={})
    coord = coordinator_module.MyTNBCoordinator(MagicMock(), entry, client)
    coord._async_import_account_statistics = AsyncMock()
    return coord


async def test_poll_outside_window_fetches(coordinator, fresh_data, set_now):
    set_now(2026, 11, 16, 14, 0)
    assert await coordinator._async_update_data() is fresh_data
    coordinator.client.async_get_all_data.assert_awaited_once()
    assert coordinator.update_interval == timedelta(hours=6)


async def test_poll_in_window_is_deferred(coordinator, fresh_data, set_now):
    coordinator.data = fresh_data
    set_now(2026, 11, 17, 0, 15)
    assert await coordinator._async_update_data() is fresh_data
    coordinator.client.async_get_all_data.assert_not_awaited()
    assert coordinator.update_interval == timedelta(minutes=20)


async def test_bad_credentials_trigger_reauth(coordinator, coordinator_module, set_now):
    set_now(2026, 11, 16, 14, 0)
    coordinator.client.async_get_all_data.side_effect = coordinator_module.MyTNBCredentialsError("bad")
    with pytest.raises(_FakeConfigEntryAuthFailed):
        await coordinator._async_update_data()
