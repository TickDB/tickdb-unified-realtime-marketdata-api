"""Test derivatives and connection queries through FastMCP using an in-memory HTTP transport."""

import json
from unittest.mock import patch

import httpx
import pytest
from mcp.server.fastmcp.exceptions import ToolError

from tickdb_mcp import client
from tickdb_mcp.server import create_mcp

CALL = "NVDA270104C00132000"
PUT = "SPY270219P00680000"
CURSOR = "12345678-abcd-4a1b-9000-0123456789ab"


async def check_call(tool, args, path, query, payload, *, status=200):
    def handler(request):
        assert request.url.path == path
        assert dict(request.url.params) == query
        assert request.headers["X-API-Key"] == "local-test"
        return httpx.Response(status, json=payload)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with (
        patch.object(client.settings, "tickdb_api_key", "local-test"),
        patch.object(client.httpx, "AsyncClient", return_value=http),
    ):
        result = await create_mcp().call_tool(tool, args)
    body = result[1] if isinstance(result, tuple) else json.loads(result[0].text)
    assert body == payload
    return body


async def test_option_directory_uses_offset_and_expired():
    args = {"symbol": "NVDA", "expiration_date": "2027-01-04", "strike_price": "132.50",
            "offset": 20000, "expired": True}
    query = {**args, "offset": "20000", "expired": "true"}
    data = {"products": [], "pagination": {"count": 0, "total": 20, "offset": 20000}}
    await check_call("get_option_contracts", args, "/v1/market/options/contracts", query,
                     {"code": 0, "data": data})


@pytest.mark.parametrize("limit", [1, 250])
async def test_option_chain_reuses_cursor_and_stops_at_empty_string(limit):
    path = "/v1/market/options/snapshot/chain"
    args = {"symbol": "NVDA", "expiration_date": "2027-01-04", "strike_price": "132.00", "limit": limit}
    query = {**args, "limit": str(limit)}
    first = await check_call("get_option_chain", args, path, query, {"code": 0, "data": {
        "results": [{"details": {"symbol": CALL}, "day": {}}], "next_cursor": CURSOR,
    }})
    last = await check_call(
        "get_option_chain", {**args, "cursor": first["data"]["next_cursor"]}, path,
        {**query, "cursor": CURSOR}, {"code": 0, "data": {
            "results": [{"details": {"symbol": "NVDA270104P00132000"}}], "next_cursor": "",
        }},
    )
    assert last["data"]["next_cursor"] == ""


@pytest.mark.parametrize("tool,wrong,expected", [
    ("get_option_chain", {"offset": 0}, "cursor"),
    ("get_option_chain", {"cursor": CURSOR, "offset": 10}, "cursor"),
    ("get_option_chain", {"expired": False}, "cursor"),
    ("get_option_chain", {"next_cursor": CURSOR}, "cursor"),
    ("get_option_contracts", {"cursor": CURSOR}, "offset"),
    ("get_option_contracts", {"cursor": None, "offset": 0}, "offset"),
])
async def test_option_pagination_rejects_unexpected_arguments(tool, wrong, expected):
    with patch.object(client, "get") as get:
        with pytest.raises(ToolError, match=expected) as caught:
            await create_mcp().call_tool(tool, {"symbol": "NVDA", **wrong})
    get.assert_not_called()
    assert CURSOR not in str(caught.value)


async def test_option_pagination_schemas_match_call_validation_after_discovery():
    server = create_mcp()
    schemas = {tool.name: tool.inputSchema for tool in await server.list_tools()}
    for name in ("get_option_chain", "get_option_contracts"):
        assert schemas[name]["additionalProperties"] is False
        with patch.object(client, "get") as get, pytest.raises(ToolError, match="page"):
            await server.call_tool(name, {"symbol": "NVDA", "page": 2})
        get.assert_not_called()


@pytest.mark.parametrize("status,code,message,hint", [
    (404, "2002", "No snapshot data available for requested contract", "get_option_contracts"),
    (503, 5004, "Options data temporarily unavailable", "retry later"),
])
async def test_option_http_errors_give_actionable_hints(status, code, message, hint):
    with pytest.raises(ToolError) as caught:
        await check_call("get_option_snapshots", {"symbols": CALL}, "/v1/market/options/snapshot",
                         {"symbols": CALL}, {"code": code, "message": message}, status=status)
    text = str(caught.value)
    assert f"TickDB error {code}: {message} (HTTP {status})" in text
    assert hint in text
    if status == 404:
        assert "or no snapshot available" in text
    assert "marked retryable" not in text


@pytest.mark.parametrize("codes", [CALL, [CALL], f"{CALL}, {CALL},{PUT}", [CALL] * 50])
async def test_snapshots_preserve_codes_and_missing_values(codes):
    wire = codes.replace(" ", "") if isinstance(codes, str) else ",".join(codes)
    payload = {"code": 0, "data": [{
        "details": {"symbol": CALL, "underlying_symbol": "NVDA"},
        "last_quote": {"timestamp_ns": "1798059599722154200", "midpoint": 0.005},
        "day": {}, "last_trade": {}, "greeks": {"delta": None}, "open_interest": 0,
    }]}
    if PUT in wire:
        payload["unavailable_symbols"] = [PUT]
    await check_call("get_option_snapshots", {"symbols": codes}, "/v1/market/options/snapshot",
                     {"symbols": wire}, payload)


@pytest.mark.parametrize("asset,code", [("options", CALL), ("futures", "ESH7")])
@pytest.mark.parametrize("tool,endpoint,param", [
    ("get_ticker", "ticker", "symbols"), ("get_order_book", "depth", "symbol"),
    ("get_kline", "kline", "symbol"), ("get_kline_latest", "kline/latest", "symbols"),
    ("get_recent_trades", "trades", "symbol"),
])
async def test_general_market_tools_accept_full_codes(asset, code, tool, endpoint, param):
    args = {param: code, "type": asset}
    if "kline" in endpoint:
        args["interval"] = "1m"
    await check_call(tool, args, f"/v1/market/{endpoint}", args, {"code": 0, "data": {}})


@pytest.mark.parametrize("args", [
    {"symbol": "SPY261222C00725000", "type": "options", "date": "20261222", "limit": 10000},
    {"symbol": "ESZ6", "type": "futures", "start_time": "2026-12-04T09:30:07-05:00",
     "end_time": "2026-12-04T14:31:07Z"},
    {"symbol": "ESZ6", "type": "futures", "start_time": "2026-12-04T14:30:07.123456781Z",
     "end_time": "2026-12-04T14:30:07.123456782Z"},
    {"symbol": "RB8888", "type": "futures", "start_time": 1796394607000, "end_time": 1796394667000},
])
async def test_historical_trade_queries(args):
    await check_call("get_recent_trades", args, "/v1/market/trades",
                     {k: str(v) for k, v in args.items()}, {"code": 0, "data": {"trades": []}})


async def test_connections_keep_pending_universe_and_empty_connections():
    data = {"api_key_id": "k1", "subscription_count": 2, "connection_count": 2, "connections": [
        {"connection_id": "a", "subscription_count": 2, "subscriptions": [
            {"symbol": CALL, "type": "options", "channel": "trade", "status": "subscribing"},
            {"universe": "US_Stock", "channel": "ticker", "status": "subscribed"},
        ]},
        {"connection_id": "b", "subscription_count": 0, "subscriptions": []},
    ]}
    await check_call("get_connection_subscriptions", {}, "/v1/connections/subscriptions", {},
                     {"code": 0, "data": data})


async def test_unavailable_connections_surface_an_error():
    with pytest.raises(ToolError, match="SUBSCRIPTIONS_UNAVAILABLE.*503.*last known state"):
        await check_call("get_connection_subscriptions", {}, "/v1/connections/subscriptions", {},
                         {"code": "SUBSCRIPTIONS_UNAVAILABLE", "message": "unavailable"}, status=503)


@pytest.mark.parametrize("tool,args", [
    ("get_available_symbols", {"market": "US", "type": "options", "exchange": "CME"}),
    ("get_available_symbols", {"market": "HK", "type": "futures", "category": "equity"}),
    ("get_available_symbols", {"market": "US", "type": "futures", "category": "unknown"}),
    ("get_option_contracts", {"symbol": CALL}),
    ("get_option_contracts", {"symbol": "A,B"}),
    ("get_option_contracts", {"symbol": "NVDA", "offset": 20001}),
    ("get_option_contracts", {"symbol": "NVDA", "expiration_date": "2027-02-29"}),
    ("get_option_contracts", {"symbol": "NVDA", "strike_price_min": -1}),
    ("get_option_contracts", {"symbol": "NVDA", "strike_price": 0, "strike_price_max": 1}),
    ("get_option_chain", {"symbol": "NVDA", "limit": 251}),
    ("get_option_chain", {"symbol": "NVDA", "strike_price_min": "12", "strike_price_max": "9"}),
    ("get_option_chain", {"symbol": "SPY", "expiration_date": "2027-01-04",
                          "expiration_date_from": "2027-01-01"}),
    ("get_option_snapshots", {"symbols": [CALL] * 51}),
    ("get_option_snapshots", {"symbols": "NVDA"}),
    ("get_option_snapshots", {"symbols": CALL + ","}),
    ("get_ticker", {"type": "options", "symbols": "NVDA.US"}),
    ("get_order_book", {"type": "options", "symbol": f"{CALL},{PUT}"}),
    ("get_recent_trades", {"symbol": "ESH7", "date": "20260230"}),
    ("get_recent_trades", {"symbol": "ESH7", "date": "20261204", "start_time": 0, "end_time": 1}),
    ("get_recent_trades", {"symbol": "ESH7", "start_time": 0}),
    ("get_recent_trades", {"symbol": "ESH7", "start_time": 2, "end_time": 1}),
    ("get_recent_trades", {"symbol": "ESH7", "start_time": "2026-12-04T10:00:00+01:00",
                           "end_time": "2026-12-04T09:00:00Z"}),
    ("get_recent_trades", {"symbol": "ESH7", "limit": 1001}),
    ("get_recent_trades", {"symbol": "SPY.US", "date": "20261204", "type": "stock"}),
])
async def test_invalid_queries_do_not_reach_the_api(tool, args):
    with patch.object(client, "get") as get, pytest.raises(ToolError):
        await create_mcp().call_tool(tool, args)
    get.assert_not_called()
