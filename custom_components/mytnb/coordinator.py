"""Data update coordinator for the Tenaga Nasional (myTNB) integration."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_last_statistics,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util.unit_conversion import EnergyConverter

from .api import (
    TIMEZONE,
    AccountData,
    EnergyPoint,
    MyTNBAuthError,
    MyTNBClient,
    MyTNBConnectionError,
    MyTNBCredentialsError,
    MyTNBDashboardData,
    maintenance_window_end,
)
from .const import (
    CONF_UPDATE_INTERVAL_HOURS,
    CURRENCY_MYR,
    DEFAULT_UPDATE_INTERVAL_HOURS,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


class MyTNBCoordinator(DataUpdateCoordinator[MyTNBDashboardData]):
    """Fetches multi-account myTNB data and imports Peak/Off-Peak/Total statistics."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: MyTNBClient) -> None:
        """Initialize the coordinator."""
        hours = entry.options.get(CONF_UPDATE_INTERVAL_HOURS, DEFAULT_UPDATE_INTERVAL_HOURS)
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(hours=hours),
        )
        self.client = client
        self._poll_interval = timedelta(hours=hours)

    async def _async_update_data(self) -> MyTNBDashboardData:
        """Fetch data and import Peak, Off-Peak, and Total long-term statistics."""
        now = datetime.now(TIMEZONE)

        window_end = maintenance_window_end(now)
        if window_end is not None and self.data is not None:
            self.update_interval = window_end - now
            _LOGGER.debug("In TNB's nightly maintenance window; deferring poll to %s", window_end)
            return self.data
        self.update_interval = self._poll_interval

        try:
            data = await self.client.async_get_all_data()
        except MyTNBCredentialsError as err:
            raise ConfigEntryAuthFailed(f"Authentication with MyTNB failed: {err}") from err
        except (MyTNBAuthError, MyTNBConnectionError) as err:
            raise UpdateFailed(f"Could not fetch data from MyTNB: {err}") from err

        # Preserve prior usage points if MDMS was transiently unavailable for a CA
        if self.data is not None:
            for ca, acc in data.accounts.items():
                prev = self.data.accounts.get(ca)
                if acc.usage_error and prev and prev.daily_points:
                    acc.daily_points = prev.daily_points
                    acc.usage = prev.usage
                    acc.usage_peak = prev.usage_peak
                    acc.usage_offpeak = prev.usage_offpeak
                    acc.cost = prev.cost
                    acc.cost_peak = prev.cost_peak
                    acc.cost_offpeak = prev.cost_offpeak
                    acc.current_usage_kwh = prev.current_usage_kwh
                    acc.current_usage_period = prev.current_usage_period
                    acc.current_cost_rm = prev.current_cost_rm
                    acc.current_cost_period = prev.current_cost_period
                    acc.projected_cost_rm = prev.projected_cost_rm
                    acc.projected_cost_period = prev.projected_cost_period
                    acc.monthly_records = prev.monthly_records
                    acc.analytics = prev.analytics

        for ca, acc in data.accounts.items():
            await self._async_import_account_statistics(ca, acc)

        return data

    async def _async_import_account_statistics(self, ca: str, acc: AccountData) -> None:
        """Import Total, Peak, and Off-Peak usage & cost statistics for Energy Dashboard."""
        series = [
            ("usage", f"MyTNB {acc.account_name} Usage", acc.usage, UnitOfEnergy.KILO_WATT_HOUR),
            ("usage_peak", f"MyTNB {acc.account_name} Peak Usage", acc.usage_peak, UnitOfEnergy.KILO_WATT_HOUR),
            ("usage_offpeak", f"MyTNB {acc.account_name} Off-Peak Usage", acc.usage_offpeak, UnitOfEnergy.KILO_WATT_HOUR),
            ("cost", f"MyTNB {acc.account_name} Cost", acc.cost, CURRENCY_MYR),
            ("cost_peak", f"MyTNB {acc.account_name} Peak Cost", acc.cost_peak, CURRENCY_MYR),
            ("cost_offpeak", f"MyTNB {acc.account_name} Off-Peak Cost", acc.cost_offpeak, CURRENCY_MYR),
        ]
        for key, label, points, unit in series:
            await self._async_insert_statistics(f"{DOMAIN}:{key}_{ca}", label, points, unit)

    async def _async_insert_statistics(
        self,
        statistic_id: str,
        name: str,
        points: list[EnergyPoint],
        unit: str,
    ) -> None:
        """Import backdated hourly-aligned points as external long-term statistics."""
        if not points:
            return

        hourly: dict[datetime, float] = {}
        for point in points:
            hour = point.start.replace(minute=0, second=0, microsecond=0)
            hourly[hour] = hourly.get(hour, 0.0) + point.value

        last_stats = await get_instance(self.hass).async_add_executor_job(
            get_last_statistics, self.hass, 1, statistic_id, True, {"sum"}
        )
        cumulative = 0.0
        last_start: datetime | None = None
        if rows := last_stats.get(statistic_id):
            cumulative = rows[0]["sum"] or 0.0
            last_start = datetime.fromtimestamp(rows[0]["start"], tz=TIMEZONE)

        stats: list[StatisticData] = []
        for hour in sorted(hourly):
            if last_start is not None and hour <= last_start:
                continue
            cumulative += hourly[hour]
            stats.append(StatisticData(start=hour, state=hourly[hour], sum=cumulative))

        if not stats:
            return

        metadata = StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name=name,
            source=DOMAIN,
            statistic_id=statistic_id,
            unit_class=EnergyConverter.UNIT_CLASS if unit == UnitOfEnergy.KILO_WATT_HOUR else None,
            unit_of_measurement=unit,
        )
        async_add_external_statistics(self.hass, metadata, stats)
        _LOGGER.debug("Imported %d statistics into %s", len(stats), statistic_id)
