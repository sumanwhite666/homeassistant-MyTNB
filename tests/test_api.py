"""Tests for the MyTNB Mobile API client and analytics."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from conftest import api


async def test_authenticate_success(client):
    uid = await client.async_authenticate()
    assert uid == "user-guid-123"
    assert client.email == "user@example.com"


async def test_authenticate_bad_credentials(client, fake_tnb):
    fake_tnb.login_ok = False
    with pytest.raises(api.MyTNBCredentialsError):
        await client.async_authenticate()


async def test_get_all_data_parses_peak_offpeak_and_analytics(client):
    data = await client.async_get_all_data()
    assert "210000000001" in data.accounts
    acc = data.accounts["210000000001"]
    assert acc.current_usage_kwh == 219.0
    assert acc.projected_cost_rm == 171.07
    assert acc.amount_due_rm == 121.0
    assert acc.recommended_budget_rm == 102.0
    assert len(acc.daily_points) == 2
    assert acc.usage_peak[0].value == 5.0
    assert acc.usage_offpeak[0].value == 10.0
    assert acc.cost_peak[0].value == 1.5
    assert acc.cost_offpeak[0].value == 2.5
    assert acc.analytics["total_peak_kwh"] == 5.0
    assert acc.analytics["total_offpeak_kwh"] == 22.0
    assert acc.monthly_records[0]["peak_kwh"] == 110.0


async def test_usage_transient_error_retries_and_recovers(client, fake_tnb):
    fake_tnb.usage_smart_fail_once = True
    data = await client.async_get_all_data()
    assert fake_tnb.usage_smart_calls == 2
    assert data.accounts["210000000001"].usage_error is None
    assert len(data.accounts["210000000001"].daily_points) == 2


@pytest.mark.parametrize(
    ("now", "expected_end"),
    [
        ((2026, 7, 15, 23, 24), None),
        ((2026, 7, 15, 23, 25), (2026, 7, 16, 0, 35)),
        ((2026, 7, 16, 0, 15), (2026, 7, 16, 0, 35)),
        ((2026, 7, 16, 0, 35), None),
    ],
)
def test_maintenance_window_end(now, expected_end):
    end = api.maintenance_window_end(datetime(*now, tzinfo=api.TIMEZONE))
    assert end == (expected_end and datetime(*expected_end, tzinfo=api.TIMEZONE))


def test_maintenance_window_uses_malaysia_time():
    end = api.maintenance_window_end(datetime(2026, 7, 15, 16, 15, tzinfo=ZoneInfo("UTC")))
    assert end == datetime(2026, 7, 16, 0, 35, tzinfo=api.TIMEZONE)
