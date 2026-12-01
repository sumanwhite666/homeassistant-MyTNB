"""Diagnostics support for the Tenaga Nasional (myTNB) integration."""

from __future__ import annotations

from typing import Any

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.redact import async_redact_data

from . import MyTNBConfigEntry
from .const import CONF_DEVICE_ID, CONF_SMARTMETER_URL

TO_REDACT = [CONF_USERNAME, CONF_PASSWORD, CONF_SMARTMETER_URL, CONF_DEVICE_ID]


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: MyTNBConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data
    data = coordinator.data

    accounts_diag: dict[str, Any] = {}
    if data:
        for ca, acc in data.accounts.items():
            accounts_diag[ca] = {
                "smart_meter_code": acc.smart_meter_code,
                "rate_category": acc.rate_category,
                "daily_points": len(acc.daily_points),
                "monthly_records": len(acc.monthly_records),
                "usage_error": acc.usage_error,
                "analytics": acc.analytics,
            }

    return {
        "entry_data": async_redact_data(entry.data, TO_REDACT),
        "last_update_success": coordinator.last_update_success,
        "accounts": accounts_diag,
    }
