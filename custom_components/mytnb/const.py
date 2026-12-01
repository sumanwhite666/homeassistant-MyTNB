"""Constants for the Tenaga Nasional (myTNB) integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "mytnb"

CONF_DEVICE_ID = "device_id"
CONF_SMARTMETER_URL = "smartmeter_url"
CONF_UPDATE_INTERVAL_HOURS = "update_interval_hours"

# Default polling interval (hours); configurable via OptionsFlow (1-24h).
DEFAULT_UPDATE_INTERVAL_HOURS = 6

FETCH_WINDOW = timedelta(days=30)
CURRENCY_MYR = "MYR"

# Approximate Peninsular Malaysia grid emission factor (kg CO2 / kWh)
GRID_CO2_KG_PER_KWH = 0.785

# Production Mobile API endpoints & constants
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

# Embedded production RSA public key from myTNB.Resources.Keys.PKey.txt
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
