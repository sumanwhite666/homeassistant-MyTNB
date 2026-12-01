# MyTNB for Home Assistant (Enhanced Mobile API v2.0)

Custom Home Assistant integration for [Tenaga Nasional Berhad (TNB)](https://www.mytnb.com.my/) electricity accounts in Malaysia, featuring full **Time-of-Use (ToU)** Peak vs Off-Peak analytics, **Energy Dashboard** integration, and three custom **Lovelace** analytics cards.

Upgraded from web-portal scraping to the **official myTNB Mobile API** (`IsUserAuthV4`, `/v3/account/GetAccount`, `GetAccountUsageSmart`, `GetAccountUsage`, `GetPrepayUsage`, `GetAccountDueAmount`, `GetAccountsCharges`, `GetAccountStatus`, `GetAccountBillPayHistoryV5`, and `GetCATREBDetails`) with hybrid **AES-256-CBC + RSA-OAEP** request encryption.

---

## Screenshots

### Custom Lovelace Analytics Cards
![myTNB Lovelace Analytics Dashboard](energy-mytnb.jpg)

### Home Assistant Energy Dashboard (Hourly Grid & Cost)
![Home Assistant Energy Dashboard](grid.jpg)

---

## Features

- **Zero-URL Setup**: Sign in directly with your myTNB **email & password** — no manual `smartmeter_url` copying required.
- **Multi-Account Auto-Discovery**: Automatically creates a separate Home Assistant device for every Contract Account linked to your profile (Smart Meter, Standard/SSMR, and Prepayment).
- **Daily & Hourly Grid Statistics (Energy Dashboard)**: Imports backdated external statistics into Home Assistant's **Energy Dashboard**:
  - `mytnb:usage_<ca>` & `mytnb:cost_<ca>` (Total Grid)
  - `mytnb:usage_peak_<ca>` & `mytnb:cost_peak_<ca>` (**Peak** Grid)
  - `mytnb:usage_offpeak_<ca>` & `mytnb:cost_offpeak_<ca>` (**Off-Peak** Grid)
- **18 Sensors per Account**:
  - Current cycle usage (`kWh`) & cost (`RM`), projected bill (`RM`)
  - Latest daily Total / Peak / Off-Peak `kWh` & cost (`RM`)
  - Amount due, bill due date, usage trend `%`, last billed month usage
  - Daily average `kWh` (with mean, median, P90, weekday vs weekend stats), effective tariff (`sen/kWh`), Peak load share `%`, estimated CO₂ (`kg`), TNB recommended energy budget, consumption spike days count, and account status.
- **Three Custom Lovelace Cards** (zero-dependency Shadow DOM Web Components):
  1. **`custom:mytnb-energy-card`** ([`lovelace/mytnb-energy-card.js`](lovelace/mytnb-energy-card.js)) — Full overview with KPIs, Peak vs Off-Peak stacked daily chart, 7-day moving average, spike markers, ToU split bar, weekday/weekend stats, monthly history, and recent bills & payments.
  2. **`custom:mytnb-tou-daily-card`** ([`lovelace/mytnb-tou-daily-card.js`](lovelace/mytnb-tou-daily-card.js)) — Dedicated graphical view of daily **ToU Peak vs Non-Peak (Off-Peak)** usage with **Side-by-Side / Stacked** bar modes and **kWh / RM** toggle.
  3. **`custom:mytnb-tou-vs-general-card`** ([`lovelace/mytnb-tou-vs-general-card.js`](lovelace/mytnb-tou-vs-general-card.js)) — **Past 6 Months ToU vs General Tariff** cost comparison using TNB RP4 Domestic Tariff rates (`+1.49 sen/kWh` Peak, `-2.60 sen/kWh` Off-Peak vs General), showing 6-month savings, Peak share vs the `63.6%` break-even threshold, and a monthly breakdown table.

---

## Installation

### Option 1: HACS (Recommended)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=sumanwhite666&repository=homeassistant-MyTNB&category=integration)

1. Open **HACS** in Home Assistant → click **⋮** (top right) → **Custom repositories**.
2. Add `https://github.com/sumanwhite666/homeassistant-MyTNB` with category **Integration** and click **Add**.
3. Search for **MyTNB** in HACS and click **Download**.
4. Restart Home Assistant.
5. Go to **Settings → Devices & Services → Add Integration**, search for **Tenaga Nasional (myTNB)**, and sign in with your myTNB email and password.

### Option 2: Manual Installation

1. Copy `custom_components/mytnb` into your Home Assistant `/config/custom_components/mytnb` directory.
2. Restart Home Assistant.
3. Go to **Settings → Devices & Services → Add Integration** and search for **Tenaga Nasional (myTNB)**.
4. Sign in with your myTNB email and password.

---

## Energy Dashboard Setup

1. Go to **Settings → Dashboards → Energy**.
2. Under **Electricity grid → Grid consumption**, click **Add Consumption**.
3. Choose either:
   - **`MyTNB <Account> Usage`** (with **`MyTNB <Account> Cost`**) for combined grid consumption, **or**
   - **`MyTNB <Account> Peak Usage`** (`MyTNB <Account> Peak Cost`) **and** **`MyTNB <Account> Off-Peak Usage`** (`MyTNB <Account> Off-Peak Cost`) as separate grid connections to track Peak vs Off-Peak energy and cost directly in the Energy Dashboard.

---

## Lovelace Cards Setup

1. Copy the card files into `/config/www/`:
   - [`lovelace/mytnb-energy-card.js`](lovelace/mytnb-energy-card.js) → `/config/www/mytnb-energy-card.js`
   - [`lovelace/mytnb-tou-daily-card.js`](lovelace/mytnb-tou-daily-card.js) → `/config/www/mytnb-tou-daily-card.js`
   - [`lovelace/mytnb-tou-vs-general-card.js`](lovelace/mytnb-tou-vs-general-card.js) → `/config/www/mytnb-tou-vs-general-card.js`
2. In Home Assistant, go to **Settings → Dashboards → ⋮ → Resources → Add Resource** and add each as **JavaScript Module**:
   - `/local/mytnb-energy-card.js`
   - `/local/mytnb-tou-daily-card.js`
   - `/local/mytnb-tou-vs-general-card.js`
3. Add the cards to your dashboard using [`lovelace/dashboard.yaml`](lovelace/dashboard.yaml) as a template (replace `sensor.mytnb_home_210000000001` with your actual entity prefix from **Settings → Devices & Services → Tenaga Nasional → Entities**):

```yaml
- type: custom:mytnb-energy-card
  entity_prefix: sensor.mytnb_home_210000000001
  title: Home Energy Analytics
  days: 21

- type: custom:mytnb-tou-daily-card
  entity_prefix: sensor.mytnb_home_210000000001   # optional; auto-detects if omitted
  title: ToU Peak vs Non-Peak Daily Usage
  days: 21
  mode: grouped   # grouped | stacked
  metric: kwh     # kwh | rm

- type: custom:mytnb-tou-vs-general-card
  entity_prefix: sensor.mytnb_home_210000000001   # optional; auto-detects if omitted
  title: Monthly ToU vs General Tariff
  months: 6
  current_tariff: auto   # auto | tou | general
```

---

## Development & Testing

```bash
pip install -r requirements-test.txt
pytest
```

---

## Disclaimer

This is an unofficial community integration and is not affiliated with or endorsed by Tenaga Nasional Berhad (TNB). Use at your own discretion.
