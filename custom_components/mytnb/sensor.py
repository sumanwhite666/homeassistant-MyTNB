"""Sensor platform for the Tenaga Nasional (myTNB) integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfEnergy, UnitOfMass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import MyTNBConfigEntry
from .api import AccountData, DailyEnergyPoint
from .const import CURRENCY_MYR
from .entity import MyTNBEntity


def _latest_active_day(acc: AccountData) -> DailyEnergyPoint | None:
    non_zero = [p for p in acc.daily_points if p.kwh > 0 or p.rm > 0]
    if non_zero:
        return non_zero[-1]
    return acc.daily_points[-1] if acc.daily_points else None


def _last_billed_month(acc: AccountData) -> dict[str, Any] | None:
    if not acc.monthly_records:
        return None
    billed = [m for m in acc.monthly_records if not m.get("not_billed")]
    if billed:
        return billed[-1]
    return acc.monthly_records[-2] if len(acc.monthly_records) >= 2 else acc.monthly_records[-1]


@dataclass(frozen=True, kw_only=True)
class MyTNBSensorDescription(SensorEntityDescription):
    """Sensor description with value and attribute extractors."""

    value_fn: Callable[[AccountData], Any]
    attrs_fn: Callable[[AccountData], dict[str, Any]] | None = None


SENSOR_DESCRIPTIONS: tuple[MyTNBSensorDescription, ...] = (
    MyTNBSensorDescription(
        key="usage_current_cycle",
        translation_key="usage_current_cycle",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        icon="mdi:flash",
        value_fn=lambda a: a.current_usage_kwh,
        attrs_fn=lambda a: {
            "ca_number": a.ca_number,
            "account_name": a.account_name,
            "period": a.current_usage_period,
            "cycle_start": a.current_cycle_start,
            "rate_category": a.rate_category,
            "rate_category_desc": a.rate_category_desc,
            "smart_meter_code": a.smart_meter_code,
            "usage_error": a.usage_error,
        },
    ),
    MyTNBSensorDescription(
        key="cost_current_cycle",
        translation_key="cost_current_cycle",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=CURRENCY_MYR,
        suggested_display_precision=2,
        icon="mdi:cash",
        value_fn=lambda a: a.current_cost_rm,
        attrs_fn=lambda a: {
            "period": a.current_cost_period,
            "cycle_start": a.current_cycle_start,
        },
    ),
    MyTNBSensorDescription(
        key="cost_projected",
        translation_key="cost_projected",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_MYR,
        suggested_display_precision=2,
        icon="mdi:chart-line",
        value_fn=lambda a: a.projected_cost_rm,
        attrs_fn=lambda a: {"period": a.projected_cost_period},
    ),
    MyTNBSensorDescription(
        key="usage_latest",
        translation_key="usage_latest",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        icon="mdi:lightning-bolt",
        value_fn=lambda a: (pt := _latest_active_day(a)) and pt.kwh,
        attrs_fn=lambda a: {
            "data_as_of": (pt := _latest_active_day(a)) and pt.iso_date,
            "cost_rm": pt.rm if pt else None,
            "peak_kwh": pt.peak_kwh if pt else None,
            "offpeak_kwh": pt.offpeak_kwh if pt else None,
            "estimated": pt.estimated if pt else None,
            "recent_days": [d.to_dict() for d in a.daily_points[-30:]],
        },
    ),
    MyTNBSensorDescription(
        key="usage_latest_peak",
        translation_key="usage_latest_peak",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        icon="mdi:weather-sunny",
        value_fn=lambda a: (pt := _latest_active_day(a)) and pt.peak_kwh,
        attrs_fn=lambda a: {
            "data_as_of": (pt := _latest_active_day(a)) and pt.iso_date,
            "peak_cost_rm": pt.peak_rm if pt else None,
        },
    ),
    MyTNBSensorDescription(
        key="usage_latest_offpeak",
        translation_key="usage_latest_offpeak",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        icon="mdi:weather-night",
        value_fn=lambda a: (pt := _latest_active_day(a)) and pt.offpeak_kwh,
        attrs_fn=lambda a: {
            "data_as_of": (pt := _latest_active_day(a)) and pt.iso_date,
            "offpeak_cost_rm": pt.offpeak_rm if pt else None,
        },
    ),
    MyTNBSensorDescription(
        key="cost_latest",
        translation_key="cost_latest",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_MYR,
        suggested_display_precision=2,
        icon="mdi:cash-clock",
        value_fn=lambda a: (pt := _latest_active_day(a)) and pt.rm,
        attrs_fn=lambda a: {
            "data_as_of": (pt := _latest_active_day(a)) and pt.iso_date,
            "peak_rm": pt.peak_rm if pt else None,
            "offpeak_rm": pt.offpeak_rm if pt else None,
        },
    ),
    MyTNBSensorDescription(
        key="amount_due",
        translation_key="amount_due",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_MYR,
        suggested_display_precision=2,
        icon="mdi:receipt-text",
        value_fn=lambda a: a.amount_due_rm,
        attrs_fn=lambda a: {
            "bill_due_date": a.bill_due_date,
            "current_charges_rm": a.current_charges_rm,
            "outstanding_charges_rm": a.outstanding_charges_rm,
            "rounding_rm": a.rounding_rm,
            "bill_pay_history": a.bill_pay_history,
        },
    ),
    MyTNBSensorDescription(
        key="bill_due_date",
        translation_key="bill_due_date",
        icon="mdi:calendar-clock",
        value_fn=lambda a: a.bill_due_date,
    ),
    MyTNBSensorDescription(
        key="usage_trend_pct",
        translation_key="usage_trend_pct",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=1,
        icon="mdi:trending-up",
        value_fn=lambda a: a.usage_trend_pct,
        attrs_fn=lambda a: {"trend_description": a.usage_trend_text},
    ),
    MyTNBSensorDescription(
        key="usage_monthly",
        translation_key="usage_monthly",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        icon="mdi:calendar-month",
        value_fn=lambda a: (m := _last_billed_month(a)) and m.get("kwh"),
        attrs_fn=lambda a: {
            "month": (m := _last_billed_month(a)) and m.get("month"),
            "cost_rm": m.get("rm") if m else None,
            "peak_kwh": m.get("peak_kwh") if m else None,
            "offpeak_kwh": m.get("offpeak_kwh") if m else None,
            "recent_months": a.monthly_records,
        },
    ),
    MyTNBSensorDescription(
        key="daily_average_kwh",
        translation_key="daily_average_kwh",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        icon="mdi:chart-bar",
        value_fn=lambda a: a.analytics.get("cycle_avg_kwh"),
        attrs_fn=lambda a: {
            "projected_cycle_kwh": a.analytics.get("projected_cycle_kwh"),
            "mean_kwh": a.analytics.get("mean_kwh"),
            "median_kwh": a.analytics.get("median_kwh"),
            "p90_kwh": a.analytics.get("p90_kwh"),
            "stdev_kwh": a.analytics.get("stdev_kwh"),
            "weekday_avg_kwh": a.analytics.get("weekday_avg_kwh"),
            "weekend_avg_kwh": a.analytics.get("weekend_avg_kwh"),
            "weekend_delta_pct": a.analytics.get("weekend_delta_pct"),
            "dow_profile": a.analytics.get("dow_profile"),
        },
    ),
    MyTNBSensorDescription(
        key="effective_tariff_rate",
        translation_key="effective_tariff_rate",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="sen/kWh",
        suggested_display_precision=2,
        icon="mdi:currency-usd",
        value_fn=lambda a: a.analytics.get("effective_rate_sen"),
    ),
    MyTNBSensorDescription(
        key="peak_share_pct",
        translation_key="peak_share_pct",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=1,
        icon="mdi:chart-pie",
        value_fn=lambda a: a.analytics.get("peak_pct"),
        attrs_fn=lambda a: {
            "offpeak_share_pct": a.analytics.get("offpeak_pct"),
            "total_peak_kwh": a.analytics.get("total_peak_kwh"),
            "total_offpeak_kwh": a.analytics.get("total_offpeak_kwh"),
        },
    ),
    MyTNBSensorDescription(
        key="estimated_co2_kg",
        translation_key="estimated_co2_kg",
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        suggested_display_precision=1,
        icon="mdi:molecule-co2",
        value_fn=lambda a: a.analytics.get("est_co2_kg"),
    ),
    MyTNBSensorDescription(
        key="recommended_budget",
        translation_key="recommended_budget",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_MYR,
        suggested_display_precision=0,
        icon="mdi:piggy-bank",
        value_fn=lambda a: a.recommended_budget_rm,
        attrs_fn=lambda a: {
            "budget_set_rm": a.budget_amount_rm,
            "avg_months": a.eb_avg_months,
        },
    ),
    MyTNBSensorDescription(
        key="anomaly_spike_count",
        translation_key="anomaly_spike_count",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="days",
        icon="mdi:alert-decagram",
        value_fn=lambda a: a.analytics.get("spike_days"),
        attrs_fn=lambda a: {
            "spikes": a.analytics.get("spikes"),
            "estimated_days": a.analytics.get("estimated_days"),
            "missing_days": a.analytics.get("missing_days"),
        },
    ),
    MyTNBSensorDescription(
        key="account_status",
        translation_key="account_status",
        icon="mdi:transmission-tower",
        value_fn=lambda a: a.disconnection_status or "Unknown",
        attrs_fn=lambda a: {
            "rate_category": a.rate_category,
            "rate_category_desc": a.rate_category_desc,
            "meter_reading_unit": a.meter_reading_unit,
            "address": a.address,
            "owner_name": a.owner_name,
        },
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MyTNBConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up MyTNB sensors for every discovered Contract Account."""
    coordinator = entry.runtime_data
    entities = [
        MyTNBSensor(coordinator, ca_number, description)
        for ca_number in coordinator.data.accounts
        for description in SENSOR_DESCRIPTIONS
    ]
    async_add_entities(entities)


class MyTNBSensor(MyTNBEntity, SensorEntity):
    """A MyTNB energy, billing, or analytics sensor."""

    entity_description: MyTNBSensorDescription

    @property
    def native_value(self) -> Any:
        acc = self._account
        if acc is None:
            return None
        return self.entity_description.value_fn(acc)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        acc = self._account
        if acc is None or self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(acc)
