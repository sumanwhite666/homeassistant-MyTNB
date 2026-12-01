"""Shared fixtures for the MyTNB Mobile API client tests."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer
import pytest

_API_PATH = Path(__file__).resolve().parents[1] / "custom_components" / "mytnb" / "api.py"
_spec = importlib.util.spec_from_file_location("mytnb_api", _API_PATH)
api = importlib.util.module_from_spec(_spec)
sys.modules["mytnb_api"] = api
_spec.loader.exec_module(api)


class FakeMobileTNB:
    """Fake MyTNB Mobile API server for testing."""

    def __init__(self) -> None:
        self.login_ok = True
        self.usage_smart_fail_once = False
        self.usage_smart_calls = 0

        self.app = web.Application()
        self.app.router.add_post("/v7/mytnbws.asmx/IsUserAuthV4", self._login)
        self.app.router.add_post("/core/api/v3/account/GetAccount", self._get_account)
        self.app.router.add_post("/core/api/v3/launch/GetAppLaunchMasterData", self._launch)
        self.app.router.add_post("/v7/mytnbws.asmx/GetAccountUsageSmart", self._usage_smart)
        self.app.router.add_post("/v7/mytnbws.asmx/GetAccountDueAmount", self._due)
        self.app.router.add_post("/v7/mytnbws.asmx/GetAccountsCharges", self._charges)
        self.app.router.add_post("/v7/mytnbws.asmx/GetAccountStatus", self._status)
        self.app.router.add_post("/v7/mytnbws.asmx/GetAccountBillPayHistoryV5", self._bill_pay)
        self.app.router.add_post("/v7/mytnbws.asmx/GetCATREBDetails", self._eb)

    async def _login(self, request: web.Request) -> web.Response:
        body = await request.json()
        assert "dt" in body and set(body["dt"].keys()) == {"ae", "ak", "av"}
        if not self.login_ok:
            return web.json_response({"d": {"ErrorCode": "8100", "DisplayMessage": "Authentication Failed"}})
        return web.json_response(
            {
                "d": {
                    "ErrorCode": "7200",
                    "data": {
                        "userID": "user-guid-123",
                        "email": "user@example.com",
                        "displayName": "Test User",
                    },
                }
            }
        )

    async def _get_account(self, request: web.Request) -> web.Response:
        return web.json_response(
            {
                "ErrorCode": "7200",
                "data": [
                    {
                        "accNum": "210000000001",
                        "accDesc": "Home",
                        "ownerName": "Test User",
                        "accountStAddress": "123 Jalan Test",
                        "isOwned": "True",
                        "SmartMeterCode": "TRIL",
                        "RateCategory": "DOM_LV_TOU",
                        "BudgetAmount": "150",
                    }
                ],
            }
        )

    async def _launch(self, request: web.Request) -> web.Response:
        return web.json_response({"ErrorCode": "7200", "data": {"Downtime": []}})

    async def _usage_smart(self, request: web.Request) -> web.Response:
        self.usage_smart_calls += 1
        if self.usage_smart_fail_once and self.usage_smart_calls == 1:
            return web.json_response({"d": {"ErrorCode": "8000", "DisplayMessage": "Temporary MDMS error"}})
        return web.json_response(
            {
                "d": {
                    "ErrorCode": "7200",
                    "data": {
                        "OtherUsageMetrics": {
                            "CurrentCycleStartDate": "15/11/2026",
                            "Usage": [
                                {"Key": "CURRENTUSAGE", "Value": "219", "SubTitle": "for 15 Nov - 29 Nov"},
                                {"Key": "AVERAGEUSAGE", "Value": "8%", "SubTitle": "More than last"},
                            ],
                            "Cost": [
                                {"Key": "CURRENTCOST", "Value": "40.20", "SubTitle": "for 15 Nov - 29 Nov"},
                                {"Key": "PROJECTEDCOST", "Value": "171.07", "SubTitle": "for 15 Nov - 14 Dec"},
                            ],
                        },
                        "ByDay": [
                            {
                                "Range": "15 Nov - 29 Nov",
                                "Days": [
                                    {
                                        "Date": "11/28/2026",
                                        "Consumption": "15",
                                        "Amount": "4.00",
                                        "IsCurrentBillCycle": True,
                                        "IsTimeOfUsage": True,
                                        "tariffBlocks": [
                                            {"BlockId": "EnergyPeakCharge", "Usage": 5.0, "Amount": 1.50},
                                            {"BlockId": "EnergyOffPeakCharge", "Usage": 10.0, "Amount": 2.50},
                                        ],
                                    },
                                    {
                                        "Date": "11/29/2026",
                                        "Consumption": "12",
                                        "Amount": "2.93",
                                        "IsCurrentBillCycle": True,
                                        "IsTimeOfUsage": True,
                                        "tariffBlocks": [
                                            {"BlockId": "EnergyPeakCharge", "Usage": 0.0, "Amount": 0.0},
                                            {"BlockId": "EnergyOffPeakCharge", "Usage": 12.0, "Amount": 2.93},
                                        ],
                                    },
                                ],
                            }
                        ],
                        "ByMonth": {
                            "Months": [
                                {
                                    "BillingNo": "001",
                                    "Month": "Nov",
                                    "Year": "2026",
                                    "UsageTotal": "414",
                                    "AmountTotal": "121.00",
                                    "IsNotBilled": False,
                                    "tariffBlocks": [
                                        {
                                            "BlockId": "BLKRP4",
                                            "RP4Usage": [
                                                {"BlockId": "TouCharge", "PeakUsage": "110", "OffPeakUsage": "304"}
                                            ],
                                        }
                                    ],
                                }
                            ]
                        },
                    },
                }
            }
        )

    async def _due(self, request: web.Request) -> web.Response:
        return web.json_response(
            {"d": {"ErrorCode": "7200", "data": {"AccountAmountDue": {"amountDue": "121.00", "billDueDate": "15/12/2026"}}}}
        )

    async def _charges(self, request: web.Request) -> web.Response:
        return web.json_response(
            {"d": {"ErrorCode": "7200", "data": {"AccountCharges": [{"CurrentCharges": 121.0, "OutstandingCharges": 0.0, "RoundingAmount": 0.02}]}}}
        )

    async def _status(self, request: web.Request) -> web.Response:
        return web.json_response(
            {"d": {"ErrorCode": "7200", "data": {"RateCategory": "DOM_LV_TOU", "TextRateCategory": "LV Domestic Peak/Off-Peak", "DisconnectionStatus": "Available"}}}
        )

    async def _bill_pay(self, request: web.Request) -> web.Response:
        return web.json_response({"d": {"ErrorCode": "7200", "data": {"BillPayHistories": []}}})

    async def _eb(self, request: web.Request) -> web.Response:
        return web.json_response({"d": {"ErrorCode": "7200", "data": {"RecommendedBudget": 102, "AvgMonthsCount": 6}}})


@pytest.fixture(autouse=True)
def fast_retries(monkeypatch):
    monkeypatch.setattr(api, "_USAGE_RETRY_DELAY", 0)


@pytest.fixture
async def fake_tnb():
    fake = FakeMobileTNB()
    server = TestServer(fake.app)
    await server.start_server()
    fake.base_url = str(server.make_url("")).rstrip("/")
    yield fake
    await server.close()


@pytest.fixture
async def session():
    async with aiohttp.ClientSession() as client_session:
        yield client_session


@pytest.fixture
def client(session, fake_tnb, monkeypatch):
    base = fake_tnb.base_url
    monkeypatch.setattr(api, "ASMX_BASE_URL", f"{base}/v7/mytnbws.asmx")
    monkeypatch.setattr(api, "AWS_CORE_BASE_URL", f"{base}/core/api")
    monkeypatch.setattr(api, "AWS_ROOT_BASE_URL", base)
    return api.MyTNBClient(session, "user@example.com", "secret")
