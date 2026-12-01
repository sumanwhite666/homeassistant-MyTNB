"""Mobile API client and energy analytics engine for MyTNB.

This module is Home Assistant-free so it can be exercised standalone and tested
directly against an aiohttp TestServer.
"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
import json
import logging
import secrets
import statistics
from typing import Any
import uuid
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import aiohttp
from cryptography.hazmat.primitives import hashes, padding as sym_padding
from cryptography.hazmat.primitives.asymmetric import padding as asym_padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

_LOGGER = logging.getLogger(__name__)

try:
    TIMEZONE: ZoneInfo | timezone = ZoneInfo("Asia/Kuala_Lumpur")
except ZoneInfoNotFoundError:
    TIMEZONE = timezone(timedelta(hours=8), name="Asia/Kuala_Lumpur")

ASMX_BASE_URL = "https://mytnbapp.tnb.com.my/v7/mytnbws.asmx"
AWS_CORE_BASE_URL = "https://api.mytnb.com.my/core/api"
AWS_ROOT_BASE_URL = "https://api.mytnb.com.my"
PREPAY_BASE_URL = "https://pprepay.mytnb.com.my"

API_KEY_ID_PROD = "E6148656-205B-494C-BC95-CC241423E72F"
X_API_KEY_PROD = "gpUS5pe4aO2yMbId7bFa13dGfYYnBWbjn3vqn0d7"
CHANNEL_PROD = "myTNB_API_Mobile"
APP_VERSION = "4.1.1"
OS_TYPE_ANDROID = "1"
DEFAULT_LANG = "EN"
GRID_CO2_KG_PER_KWH = 0.785

PKEY_XML_PROD = (
    "<RSAKeyValue>"
    "<Modulus>2PUbfII3l4qZYNfvoIavtqL5PoXbnX093tJFHjre6Bspsy8gPMBoerv/GsjOpWVlf44y"
    "9ey9XUBuIzFYLYmtfAG0CQX90pJ4aDgnUpCiw02D/NShwVRwmujyFjhB3TbeBbHofue/4KHZrbz2U"
    "QD0AgnC/HZiHRp2rFoWRGcud+xrUH6NJiF5YPYRgGKRi/s0xOn4xHgU2kpDCuE9/u2HFwxcJQZM+ek"
    "QNzo3OMSM53IiTZocToVEi82fJRCBiVuprgR3kpoK9gwQkvoScRNY8qcEhLmQr/qJKoI6jBLLkgdvK"
    "JoqAlUtKGy9XBsI5v9JNV0p5IHFgyAhxP701uHKIQ==</Modulus>"
    "<Exponent>AQAB</Exponent>"
    "</RSAKeyValue>"
)

# Nightly maintenance window (23:25 - 00:35 MYT)
MAINTENANCE_WINDOW_START = time(23, 25)
MAINTENANCE_WINDOW_END = time(0, 35)

_REQUEST_TIMEOUT = 45
_USAGE_RETRIES = 2
_USAGE_RETRY_DELAY = 1.5


class MyTNBError(Exception):
    """Base error for the MyTNB client."""

    def __init__(self, message: str, error_code: str | None = None) -> None:
        super().__init__(message)
        self.error_code = error_code


class MyTNBAuthError(MyTNBError):
    """Authentication or session rejection error."""


class MyTNBCredentialsError(MyTNBAuthError):
    """Email or password rejected by IsUserAuthV4."""


class MyTNBConnectionError(MyTNBError):
    """Transient network, timeout, or server-side failure."""


@dataclass(frozen=True, slots=True)
class EnergyPoint:
    """A single metered interval for Energy Dashboard statistics."""

    start: datetime
    value: float


@dataclass(slots=True)
class DailyEnergyPoint:
    """Daily smart meter breakdown including Peak/Off-Peak ToU and anomaly flags."""

    date: str
    iso_date: str
    weekday: str
    weekday_idx: int
    is_weekend: bool
    start: datetime
    kwh: float
    rm: float
    peak_kwh: float
    peak_rm: float
    offpeak_kwh: float
    offpeak_rm: float
    effective_rate_sen: float
    estimated: bool
    missing: bool
    is_current_cycle: bool
    cycle_range: str
    ma7_kwh: float | None = None
    z_score: float = 0.0
    is_spike: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.iso_date,
            "weekday": self.weekday,
            "kwh": self.kwh,
            "rm": self.rm,
            "peak_kwh": self.peak_kwh,
            "peak_rm": self.peak_rm,
            "offpeak_kwh": self.offpeak_kwh,
            "offpeak_rm": self.offpeak_rm,
            "effective_rate_sen": self.effective_rate_sen,
            "ma7_kwh": self.ma7_kwh,
            "z_score": self.z_score,
            "is_spike": self.is_spike,
            "estimated": self.estimated,
            "missing": self.missing,
        }


@dataclass(slots=True)
class AccountData:
    """Complete normalized usage, billing, ToU, and analytics data for one CA."""

    ca_number: str
    account_name: str
    owner_name: str
    address: str
    is_owner: bool
    is_smart_meter: bool
    smart_meter_code: str
    is_prepayment: bool
    is_ssmr: bool
    rate_category: str
    rate_category_desc: str
    meter_reading_unit: str
    disconnection_status: str

    current_usage_kwh: float | None = None
    current_usage_period: str | None = None
    current_cost_rm: float | None = None
    current_cost_period: str | None = None
    projected_cost_rm: float | None = None
    projected_cost_period: str | None = None
    current_cycle_start: str | None = None
    usage_trend_pct: float | None = None
    usage_trend_text: str | None = None

    amount_due_rm: float | None = None
    bill_due_date: str | None = None
    current_charges_rm: float | None = None
    outstanding_charges_rm: float | None = None
    rounding_rm: float | None = None

    budget_amount_rm: float | None = None
    recommended_budget_rm: float | None = None
    eb_avg_months: int | None = None

    daily_points: list[DailyEnergyPoint] = field(default_factory=list)
    usage: list[EnergyPoint] = field(default_factory=list)
    usage_peak: list[EnergyPoint] = field(default_factory=list)
    usage_offpeak: list[EnergyPoint] = field(default_factory=list)
    cost: list[EnergyPoint] = field(default_factory=list)
    cost_peak: list[EnergyPoint] = field(default_factory=list)
    cost_offpeak: list[EnergyPoint] = field(default_factory=list)

    monthly_records: list[dict[str, Any]] = field(default_factory=list)
    bill_pay_history: list[dict[str, Any]] = field(default_factory=list)
    analytics: dict[str, Any] = field(default_factory=dict)
    usage_error: str | None = None


@dataclass(slots=True)
class MyTNBDashboardData:
    """Top-level coordinator payload across all linked Contract Accounts."""

    user_id: str
    email: str
    display_name: str
    accounts: dict[str, AccountData] = field(default_factory=dict)
    downtimes: list[dict[str, Any]] = field(default_factory=list)


def maintenance_window_end(now: datetime) -> datetime | None:
    """Return when TNB's nightly maintenance window ends, or None if outside it."""
    local = now.astimezone(TIMEZONE)
    if local.time() >= MAINTENANCE_WINDOW_START:
        end_date = local.date() + timedelta(days=1)
    elif local.time() < MAINTENANCE_WINDOW_END:
        end_date = local.date()
    else:
        return None
    return datetime.combine(end_date, MAINTENANCE_WINDOW_END, tzinfo=TIMEZONE)


def load_rsa_public_key_from_xml(xml_str: str) -> rsa.RSAPublicKey:
    """Parse a .NET <RSAKeyValue> XML string into an RSAPublicKey."""
    root = ET.fromstring(xml_str)
    modulus_b64 = root.findtext("Modulus")
    exponent_b64 = root.findtext("Exponent")
    if not modulus_b64 or not exponent_b64:
        raise ValueError("Invalid RSAKeyValue XML")
    n = int.from_bytes(base64.b64decode(modulus_b64), "big")
    e = int.from_bytes(base64.b64decode(exponent_b64), "big")
    return rsa.RSAPublicNumbers(e, n).public_key()


def encrypt_payload(payload: dict[str, Any], public_key: rsa.RSAPublicKey) -> dict[str, Any]:
    """Encrypt an inner JSON payload with AES-256-CBC + RSA-OAEP (SHA-1)."""
    plaintext = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    aes_key = secrets.token_bytes(32)
    aes_iv = secrets.token_bytes(16)

    padder = sym_padding.PKCS7(128).padder()
    padded = padder.update(plaintext) + padder.finalize()
    encryptor = Cipher(algorithms.AES(aes_key), modes.CBC(aes_iv)).encryptor()
    ciphertext = encryptor.update(padded) + encryptor.finalize()

    encrypted_key = public_key.encrypt(
        aes_key,
        asym_padding.OAEP(
            mgf=asym_padding.MGF1(algorithm=hashes.SHA1()),
            algorithm=hashes.SHA1(),
            label=None,
        ),
    )

    return {
        "dt": {
            "ae": base64.b64encode(ciphertext).decode("ascii"),
            "ak": base64.b64encode(encrypted_key).decode("ascii"),
            "av": base64.b64encode(aes_iv).decode("ascii"),
        }
    }


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return bool(value)


def _parse_date(date_str: str | None) -> datetime | None:
    if not date_str:
        return None
    for fmt in ("%m/%d/%Y", "%d/%m/%Y", "%Y-%m-%d", "%Y%m%d"):
        try:
            d = datetime.strptime(date_str.strip(), fmt)
            return d.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=TIMEZONE)
        except ValueError:
            continue
    return None


def _parse_dotnet_date(val: str | None) -> str | None:
    if not val:
        return None
    if val.startswith("/Date(") and val.endswith(")/"):
        try:
            ms = int(val[6:-2].split("+")[0].split("-")[0])
            return datetime.fromtimestamp(ms / 1000, tz=TIMEZONE).strftime("%Y-%m-%d")
        except (ValueError, OSError):
            return val
    return val


def _extract_day_tou(day_obj: dict[str, Any]) -> tuple[float, float, float, float]:
    peak_kwh = peak_rm = off_kwh = off_rm = 0.0
    for blk in day_obj.get("tariffBlocks") or []:
        bid = str(blk.get("BlockId") or "")
        u = _to_float(blk.get("Usage")) or 0.0
        a = _to_float(blk.get("Amount")) or 0.0
        if bid == "EnergyPeakCharge":
            peak_kwh += u
            peak_rm += a
        elif bid == "EnergyOffPeakCharge":
            off_kwh += u
            off_rm += a
    return peak_kwh, peak_rm, off_kwh, off_rm


def _extract_month_tou(month_obj: dict[str, Any]) -> tuple[float, float]:
    peak_kwh = offpeak_kwh = 0.0
    for blk in month_obj.get("tariffBlocks") or []:
        if blk.get("RP4Usage"):
            for rp4 in blk.get("RP4Usage") or []:
                peak_kwh += _to_float(rp4.get("PeakUsage")) or 0.0
                offpeak_kwh += _to_float(rp4.get("OffPeakUsage")) or 0.0
    return round(peak_kwh, 2), round(offpeak_kwh, 2)


def build_account_data(
    acc: dict[str, Any],
    usage_data: dict[str, Any],
    due_data: dict[str, Any],
    charges_data: dict[str, Any],
    status_data: dict[str, Any],
    bill_pay_data: dict[str, Any],
    eb_data: dict[str, Any],
    *,
    usage_error: str | None = None,
) -> AccountData:
    """Normalize and compute deep analytics for a single Contract Account."""
    ca = str(acc.get("accNum", ""))
    is_owner = _to_bool(acc.get("isOwned", False))
    meter_code = str(acc.get("SmartMeterCode") or acc.get("smartMeterCode") or "")
    is_smart = bool(_to_bool(acc.get("isTaggedSmartMeter")) or meter_code)
    is_prepay = _to_bool(acc.get("IsPrepaymentCA", False))
    is_ssmr = _to_bool(acc.get("isTaggedSMR", False))

    due_info = due_data.get("AccountAmountDue") or {}
    charges_list = charges_data.get("AccountCharges") or []
    charge_obj = charges_list[0] if charges_list else {}

    out = AccountData(
        ca_number=ca,
        account_name=acc.get("accDesc") or acc.get("ownerName") or ca,
        owner_name=acc.get("ownerName") or acc.get("accountOwnerName") or "",
        address=acc.get("accountStAddress") or "",
        is_owner=is_owner,
        is_smart_meter=is_smart,
        smart_meter_code=meter_code,
        is_prepayment=is_prepay,
        is_ssmr=is_ssmr,
        rate_category=status_data.get("RateCategory") or acc.get("RateCategory") or "",
        rate_category_desc=status_data.get("TextRateCategory") or "",
        meter_reading_unit=status_data.get("MeterReadingUnit") or "",
        disconnection_status=status_data.get("DisconnectionStatus") or "",
        amount_due_rm=_to_float(due_info.get("amountDue") or charge_obj.get("AmountDue")),
        bill_due_date=due_info.get("billDueDate") or charge_obj.get("DueDate") or None,
        current_charges_rm=_to_float(charge_obj.get("CurrentCharges")),
        outstanding_charges_rm=_to_float(charge_obj.get("OutstandingCharges")),
        rounding_rm=_to_float(charge_obj.get("RoundingAmount")),
        budget_amount_rm=_to_float(acc.get("BudgetAmount")),
        recommended_budget_rm=_to_float(eb_data.get("RecommendedBudget")),
        eb_avg_months=eb_data.get("AvgMonthsCount"),
        usage_error=usage_error,
    )

    # Current cycle metrics
    if is_prepay:
        cur = ((usage_data.get("usage") or {}).get("currentBillPeriod")) or {}
        out.current_usage_kwh = _to_float(cur.get("usage"))
        out.current_cost_rm = _to_float(cur.get("amount"))
        est = ((usage_data.get("usage") or {}).get("estimatedUsage")) or {}
        out.projected_cost_rm = _to_float(est.get("amount"))
    elif is_smart:
        metrics = usage_data.get("OtherUsageMetrics") or {}
        out.current_cycle_start = metrics.get("CurrentCycleStartDate")
        for item in metrics.get("Usage") or []:
            k = item.get("Key")
            if k == "CURRENTUSAGE":
                out.current_usage_kwh = _to_float(item.get("Value"))
                out.current_usage_period = item.get("SubTitle")
            elif k == "AVERAGEUSAGE":
                out.usage_trend_pct = _to_float(str(item.get("Value", "")).replace("%", ""))
                out.usage_trend_text = item.get("SubTitle")
        for item in metrics.get("Cost") or []:
            k = item.get("Key")
            if k == "CURRENTCOST":
                out.current_cost_rm = _to_float(item.get("Value"))
                out.current_cost_period = item.get("SubTitle")
            elif k == "PROJECTEDCOST":
                out.projected_cost_rm = _to_float(item.get("Value"))
                out.projected_cost_period = item.get("SubTitle")

    # Daily breakdown + Peak / Off-Peak
    raw_days: list[dict[str, Any]] = []
    if is_prepay:
        for bucket in usage_data.get("byDay") or []:
            rng = bucket.get("range") or ""
            for d in bucket.get("days") or []:
                raw_days.append({"_range": rng, **d})
    else:
        for bucket in usage_data.get("ByDay") or []:
            rng = bucket.get("Range") or ""
            for d in bucket.get("Days") or []:
                raw_days.append({"_range": rng, **d})

    dedup_days: dict[str, DailyEnergyPoint] = {}
    for d in raw_days:
        date_str = d.get("Date") or d.get("date")
        start_dt = _parse_date(date_str)
        if start_dt is None:
            continue
        kwh = _to_float(d.get("Consumption") if "Consumption" in d else d.get("consumption")) or 0.0
        rm = _to_float(d.get("Amount") if "Amount" in d else d.get("amount")) or 0.0
        peak_kwh, peak_rm, off_kwh, off_rm = _extract_day_tou(d)
        is_tou = bool(d.get("IsTimeOfUsage")) or (peak_kwh > 0 or off_kwh > 0)
        if not is_tou and kwh > 0:
            off_kwh = kwh
            off_rm = rm
        eff_sen = round((rm / kwh) * 100.0, 2) if kwh > 0 else 0.0
        iso = start_dt.date().isoformat()
        dedup_days[iso] = DailyEnergyPoint(
            date=date_str or iso,
            iso_date=iso,
            weekday=start_dt.strftime("%a"),
            weekday_idx=start_dt.weekday(),
            is_weekend=start_dt.weekday() >= 5,
            start=start_dt,
            kwh=round(kwh, 3),
            rm=round(rm, 2),
            peak_kwh=round(peak_kwh, 3),
            peak_rm=round(peak_rm, 2),
            offpeak_kwh=round(off_kwh, 3),
            offpeak_rm=round(off_rm, 2),
            effective_rate_sen=eff_sen,
            estimated=bool(d.get("IsEstimatedReading") or d.get("isEstimatedReading")),
            missing=bool(d.get("IsMissingReading") or d.get("isMissingReading")),
            is_current_cycle=bool(d.get("IsCurrentBillCycle")),
            cycle_range=d.get("_range") or "",
        )

    daily_pts = [dedup_days[k] for k in sorted(dedup_days.keys())]
    non_zero = [p.kwh for p in daily_pts if p.kwh > 0]
    mean_nz = statistics.mean(non_zero) if non_zero else 0.0
    median_nz = statistics.median(non_zero) if non_zero else 0.0
    stdev_nz = statistics.pstdev(non_zero) if len(non_zero) > 1 else 0.0
    sorted_nz = sorted(non_zero)
    p90_nz = sorted_nz[int(0.9 * (len(sorted_nz) - 1))] if sorted_nz else 0.0

    spikes: list[dict[str, Any]] = []
    for idx, pt in enumerate(daily_pts):
        win = [p.kwh for p in daily_pts[max(0, idx - 6) : idx + 1] if p.kwh > 0]
        if win:
            pt.ma7_kwh = round(sum(win) / len(win), 2)
        if pt.kwh > 0 and stdev_nz > 0:
            z = (pt.kwh - mean_nz) / stdev_nz
            pt.z_score = round(z, 2)
            pt.is_spike = z >= 1.5 and pt.kwh >= median_nz * 1.3
            if pt.is_spike:
                spikes.append({"date": pt.iso_date, "kwh": pt.kwh, "rm": pt.rm, "z_score": pt.z_score})

        # Only import active/published days into Energy Dashboard statistics
        if pt.kwh > 0 or pt.rm > 0:
            out.usage.append(EnergyPoint(start=pt.start, value=pt.kwh))
            out.usage_peak.append(EnergyPoint(start=pt.start, value=pt.peak_kwh))
            out.usage_offpeak.append(EnergyPoint(start=pt.start, value=pt.offpeak_kwh))
            out.cost.append(EnergyPoint(start=pt.start, value=pt.rm))
            out.cost_peak.append(EnergyPoint(start=pt.start, value=pt.peak_rm))
            out.cost_offpeak.append(EnergyPoint(start=pt.start, value=pt.offpeak_rm))

    out.daily_points = daily_pts

    # Monthly breakdown
    raw_months = (
        ((usage_data.get("byMonth") or {}).get("months"))
        if is_prepay
        else ((usage_data.get("ByMonth") or {}).get("Months"))
    ) or []
    for m in raw_months:
        m_kwh = _to_float(m.get("UsageTotal") if "UsageTotal" in m else m.get("usageTotal")) or 0.0
        m_rm = _to_float(m.get("AmountTotal") if "AmountTotal" in m else m.get("amountTotal")) or 0.0
        p_kwh, o_kwh = _extract_month_tou(m)
        out.monthly_records.append(
            {
                "month": f"{m.get('Month') or m.get('month')} {m.get('Year') or m.get('year')}",
                "billing_no": m.get("BillingNo") or m.get("billingNo") or "",
                "kwh": round(m_kwh, 2),
                "rm": round(m_rm, 2),
                "peak_kwh": p_kwh,
                "offpeak_kwh": o_kwh,
                "effective_rate_sen": round((m_rm / m_kwh) * 100.0, 2) if m_kwh > 0 else 0.0,
                "not_billed": bool(m.get("IsNotBilled") or m.get("isNotBilled") or m.get("IsUnbilled")),
            }
        )

    if not is_smart and not is_prepay and out.monthly_records:
        out.current_usage_kwh = out.monthly_records[-1]["kwh"]
        out.current_cost_rm = out.monthly_records[-1]["rm"]

    # Day-of-week & summary analytics
    dow_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    dow_profile: list[dict[str, Any]] = []
    for d_idx, d_name in enumerate(dow_names):
        b = [p for p in daily_pts if p.weekday_idx == d_idx and p.kwh > 0]
        dow_profile.append(
            {
                "day": d_name,
                "avg_kwh": round(statistics.mean([p.kwh for p in b]), 2) if b else 0.0,
                "avg_peak_kwh": round(statistics.mean([p.peak_kwh for p in b]), 2) if b else 0.0,
                "avg_offpeak_kwh": round(statistics.mean([p.offpeak_kwh for p in b]), 2) if b else 0.0,
            }
        )

    wd = [p.kwh for p in daily_pts if not p.is_weekend and p.kwh > 0]
    we = [p.kwh for p in daily_pts if p.is_weekend and p.kwh > 0]
    wd_avg = round(statistics.mean(wd), 2) if wd else 0.0
    we_avg = round(statistics.mean(we), 2) if we else 0.0
    we_delta = round(((we_avg - wd_avg) / wd_avg) * 100.0, 1) if wd_avg > 0 else 0.0

    total_kwh = round(sum(p.kwh for p in daily_pts), 2)
    total_rm = round(sum(p.rm for p in daily_pts), 2)
    total_peak = round(sum(p.peak_kwh for p in daily_pts), 2)
    total_offpeak = round(sum(p.offpeak_kwh for p in daily_pts), 2)
    peak_pct = round((total_peak / total_kwh) * 100.0, 1) if total_kwh > 0 else 0.0
    offpeak_pct = round(100.0 - peak_pct, 1) if total_kwh > 0 else 0.0

    cycle_days = [p for p in daily_pts if p.is_current_cycle and p.kwh > 0]
    if not cycle_days and daily_pts:
        last_rng = daily_pts[-1].cycle_range
        cycle_days = [p for p in daily_pts if p.cycle_range == last_rng and p.kwh > 0]
    cycle_avg = round(statistics.mean([p.kwh for p in cycle_days]), 2) if cycle_days else round(mean_nz, 2)

    eff_sen = (
        round((out.current_cost_rm / out.current_usage_kwh) * 100.0, 2)
        if out.current_usage_kwh and out.current_cost_rm and out.current_usage_kwh > 0
        else (round((total_rm / total_kwh) * 100.0, 2) if total_kwh > 0 else 0.0)
    )

    out.analytics = {
        "mean_kwh": round(mean_nz, 2),
        "median_kwh": round(median_nz, 2),
        "stdev_kwh": round(stdev_nz, 2),
        "p90_kwh": round(p90_nz, 2),
        "cycle_avg_kwh": cycle_avg,
        "projected_cycle_kwh": round(cycle_avg * 30.0, 1) if cycle_avg > 0 else 0.0,
        "weekday_avg_kwh": wd_avg,
        "weekend_avg_kwh": we_avg,
        "weekend_delta_pct": we_delta,
        "total_peak_kwh": total_peak,
        "total_offpeak_kwh": total_offpeak,
        "peak_pct": peak_pct,
        "offpeak_pct": offpeak_pct,
        "effective_rate_sen": eff_sen,
        "est_co2_kg": round((out.current_usage_kwh or total_kwh) * GRID_CO2_KG_PER_KWH, 1),
        "spike_days": len(spikes),
        "spikes": spikes,
        "estimated_days": sum(1 for p in daily_pts if p.estimated),
        "missing_days": sum(1 for p in daily_pts if p.missing),
        "dow_profile": dow_profile,
    }

    for grp in bill_pay_data.get("BillPayHistories") or []:
        for item in grp.get("BillPayHistoryData") or []:
            out.bill_pay_history.append(
                {
                    "date": _parse_dotnet_date(item.get("BillOrPaymentDate")) or "",
                    "type": item.get("HistoryType") or "",
                    "description": item.get("DateAndHistoryType") or "",
                    "amount_rm": _to_float(item.get("Amount")) or 0.0,
                    "reference": item.get("DetailedInfoNumber") or "",
                }
            )
    out.bill_pay_history = out.bill_pay_history[:12]

    return out


class MyTNBClient:
    """Async client for the MyTNB mobile APIs."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
        *,
        device_id: str | None = None,
        lang: str = DEFAULT_LANG,
    ) -> None:
        self._session = session
        self._username = username
        self._password = password
        self._device_id = device_id or str(uuid.uuid4())
        self._lang = lang
        self._public_key = load_rsa_public_key_from_xml(PKEY_XML_PROD)
        self.user_id: str | None = None
        self.email: str = username
        self.display_name: str = ""
        self._access_token: str | None = None

    async def _post_json(
        self,
        url: str,
        body: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        req_headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if headers:
            req_headers.update(headers)
        try:
            async with self._session.post(
                url,
                json=body,
                headers=req_headers,
                timeout=aiohttp.ClientTimeout(total=_REQUEST_TIMEOUT),
            ) as resp:
                if resp.status >= 400:
                    text = await resp.text()
                    raise MyTNBConnectionError(f"HTTP {resp.status} from {url}: {text[:200]}")
                return await resp.json(content_type=None)
        except MyTNBError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError, json.JSONDecodeError) as err:
            raise MyTNBConnectionError(f"Request to {url} failed: {err}") from err

    async def _post_encrypted_asmx(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        resp = await self._post_json(
            f"{ASMX_BASE_URL}/{method}",
            encrypt_payload(payload, self._public_key),
        )
        root = resp.get("d", resp)
        self._check_error_code(root, is_login=(method == "IsUserAuthV4"))
        return root

    async def _post_encrypted_aws(
        self,
        url: str,
        payload: dict[str, Any],
        *,
        check_error_code: bool = True,
    ) -> dict[str, Any]:
        resp = await self._post_json(
            url,
            encrypt_payload(payload, self._public_key),
            headers={"x-api-key": X_API_KEY_PROD},
        )
        root = resp.get("d", resp)
        if check_error_code:
            self._check_error_code(root, is_login=False)
        return root

    @staticmethod
    def _check_error_code(root: dict[str, Any], *, is_login: bool) -> None:
        code = str(root.get("ErrorCode", ""))
        if code and code != "7200":
            msg = root.get("DisplayMessage") or root.get("ErrorMessage") or f"API error {code}"
            if code == "8100":
                if is_login:
                    raise MyTNBCredentialsError(msg, error_code=code)
                raise MyTNBAuthError(msg, error_code=code)
            raise MyTNBError(msg, error_code=code)

    def _usr_inf(self, *, include_whitelist: bool = False) -> dict[str, Any]:
        info: dict[str, Any] = {
            "eid": self.email,
            "sspuid": self.user_id or "",
            "did": self._device_id,
            "ft": "",
            "lang": self._lang,
            "sec_auth_k1": API_KEY_ID_PROD,
            "sec_auth_k2": "",
            "ses_param1": "",
            "ses_param2": "",
        }
        if include_whitelist:
            info["IsWhiteList"] = False
        return info

    def _device_inf(self, *, include_version_code: bool = False) -> dict[str, Any]:
        info: dict[str, Any] = {
            "DeviceId": self._device_id,
            "AppVersion": APP_VERSION,
            "OsType": OS_TYPE_ANDROID,
            "OsVersion": "15",
            "DeviceDesc": self._lang,
        }
        if include_version_code:
            info["DeviceDesc"] = ""
            info["VersionCode"] = ""
        return info

    async def async_authenticate(self) -> str:
        """Authenticate via IsUserAuthV4 and return user_id (sspuid)."""
        payload = {
            "usrInf": self._usr_inf(),
            "deviceInf": self._device_inf(),
            "password": self._password,
        }
        root = await self._post_encrypted_asmx("IsUserAuthV4", payload)
        data = root.get("data") or {}
        user_id = data.get("userID")
        if not user_id:
            raise MyTNBCredentialsError("Login succeeded without userID")
        self.user_id = user_id
        self.email = data.get("email") or self._username
        self.display_name = data.get("displayName") or self.email
        return user_id

    async def async_get_accounts(self) -> list[dict[str, Any]]:
        """List all linked Contract Accounts."""
        if not self.user_id:
            await self.async_authenticate()
        payload = {
            "usrInf": self._usr_inf(include_whitelist=True),
            "featureInfo": [],
            "deviceInf": self._device_inf(include_version_code=True),
        }
        root = await self._post_encrypted_aws(f"{AWS_CORE_BASE_URL}/v3/account/GetAccount", payload)
        return root.get("data") or []

    async def async_get_access_token(self) -> str:
        """Fetch JWT access token for Prepayment REST endpoints."""
        if not self.user_id:
            await self.async_authenticate()
        url = f"{AWS_ROOT_BASE_URL}/general/user-svc/api/v1/token/GetAccessToken?environment=Prod"
        root = await self._post_encrypted_aws(
            url,
            {"Channel": CHANNEL_PROD, "UserId": self.user_id},
            check_error_code=False,
        )
        token = (root.get("content") or {}).get("accessToken")
        if not token:
            raise MyTNBAuthError("Unable to obtain JWT access token")
        self._access_token = token
        return token

    async def _fetch_usage_with_retry(
        self,
        ca: str,
        *,
        is_owner: bool,
        is_smart: bool,
        meter_code: str,
        is_prepay: bool,
        is_ssmr: bool,
    ) -> tuple[dict[str, Any], str | None]:
        last_err: str | None = None
        for attempt in range(_USAGE_RETRIES):
            try:
                if is_prepay:
                    token = self._access_token or await self.async_get_access_token()
                    view_info = json.dumps(
                        {
                            "DeviceToken": "",
                            "AppVersion": APP_VERSION,
                            "RoleId": "",
                            "Lang": self._lang,
                            "FontSize": "N",
                            "OSType": OS_TYPE_ANDROID,
                        },
                        separators=(",", ":"),
                    )
                    resp = await self._post_json(
                        f"{PREPAY_BASE_URL}/prepayment-be-svc/api/v1/Use/GetPrepayUsage",
                        {
                            "UserID": self.user_id,
                            "Email": self.email,
                            "ContractAccountNumber": ca,
                            "Language": self._lang,
                        },
                        headers={
                            "Authorization": f"Bearer {token}",
                            "x-api-key": X_API_KEY_PROD,
                            "ViewInfo": view_info,
                        },
                    )
                    return resp.get("content") or resp, None
                if is_smart:
                    root = await self._post_encrypted_asmx(
                        "GetAccountUsageSmart",
                        {
                            "contractAccount": ca,
                            "isOwner": is_owner,
                            "usrInf": self._usr_inf(),
                            "MeterCode": meter_code,
                        },
                    )
                    return root.get("data") or {}, None
                root = await self._post_encrypted_asmx(
                    "GetAccountUsage",
                    {
                        "contractAccount": ca,
                        "isOwner": is_owner,
                        "usrInf": self._usr_inf(),
                        "accountType": "SMR" if is_ssmr else "",
                    },
                )
                return root.get("data") or {}, None
            except MyTNBError as err:
                last_err = str(err)
                if attempt < _USAGE_RETRIES - 1:
                    await asyncio.sleep(_USAGE_RETRY_DELAY)
        _LOGGER.warning("Usage fetch for CA %s failed after retries: %s", ca, last_err)
        return {}, last_err

    async def _safe_asmx(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            root = await self._post_encrypted_asmx(method, payload)
            return root.get("data") or {}
        except MyTNBError as err:
            _LOGGER.debug("%s failed: %s", method, err)
            return {}

    async def async_get_all_data(self) -> MyTNBDashboardData:
        """Authenticate, discover all CAs, and fetch usage, billing, and analytics."""
        await self.async_authenticate()
        accounts = await self.async_get_accounts()

        downtimes: list[dict[str, Any]] = []
        try:
            launch = await self._post_encrypted_aws(
                f"{AWS_CORE_BASE_URL}/v3/launch/GetAppLaunchMasterData",
                {"usrInf": self._usr_inf()},
            )
            downtimes = ((launch.get("data") or {}).get("Downtime")) or []
        except MyTNBError:
            pass

        result = MyTNBDashboardData(
            user_id=self.user_id or "",
            email=self.email,
            display_name=self.display_name,
            downtimes=downtimes,
        )

        for acc in accounts:
            ca = str(acc.get("accNum", ""))
            if not ca:
                continue
            is_owner = _to_bool(acc.get("isOwned", False))
            meter_code = str(acc.get("SmartMeterCode") or acc.get("smartMeterCode") or "")
            is_smart = bool(_to_bool(acc.get("isTaggedSmartMeter")) or meter_code)
            is_prepay = _to_bool(acc.get("IsPrepaymentCA", False))
            is_ssmr = _to_bool(acc.get("isTaggedSMR", False))

            usage_data, usage_err = await self._fetch_usage_with_retry(
                ca,
                is_owner=is_owner,
                is_smart=is_smart,
                meter_code=meter_code,
                is_prepay=is_prepay,
                is_ssmr=is_ssmr,
            )

            due_data, charges_data, status_data, bill_pay_data, eb_data = await asyncio.gather(
                self._safe_asmx(
                    "GetAccountDueAmount",
                    {"contractAccount": ca, "isOwnedAccount": is_owner, "usrInf": self._usr_inf()},
                ),
                self._safe_asmx(
                    "GetAccountsCharges",
                    {"usrInf": self._usr_inf(), "accounts": [ca], "isOwnedAccount": is_owner},
                ),
                self._safe_asmx(
                    "GetAccountStatus",
                    {"contractAccount": ca, "isOwner": is_owner, "usrInf": self._usr_inf()},
                ),
                self._safe_asmx(
                    "GetAccountBillPayHistoryV5",
                    {
                        "usrInf": self._usr_inf(),
                        "contractAccount": ca,
                        "isOwnedAccount": is_owner,
                        "accountType": "UTIL",
                    },
                ),
                self._safe_asmx(
                    "GetCATREBDetails",
                    {"usrInf": self._usr_inf(), "CaNumber": ca},
                ),
            )

            result.accounts[ca] = build_account_data(
                acc,
                usage_data,
                due_data,
                charges_data,
                status_data,
                bill_pay_data,
                eb_data,
                usage_error=usage_err,
            )

        return result
