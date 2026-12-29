"""Market data tools — quotes, K-lines, depth, trades, symbol discovery."""

import re
from datetime import UTC, datetime
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import Field

import tickdb_mcp.client as api
from tickdb_mcp.tools.options import contract_codes

_CONTRACT_SYMBOL = (
    "One symbol: US/HK/CN stocks, US options, US/CN/HK futures or crypto. "
    "Use full contract codes such as NVDA270104C00132000 or ESH7 without a market suffix."
)


Exchange = Literal["CME", "CBOT", "NYMEX", "COMEX"]
Category = Literal[
    "energy", "freight", "equity", "metals", "agricultural", "weather", "commodity_index",
    "foreign_exchange", "interest_rate", "housing",
]


def _trade_time_ns(value: int | str) -> int:
    """Compare instants without rounding fine RFC 3339 fractions. Send original values."""
    if isinstance(value, int) or value.isdecimal():
        return int(value) * 1_000_000
    match = re.fullmatch(
        r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?(Z|[+-]\d\d:[0-5]\d)",
        value.upper(),
    )
    if not match:
        raise ValueError("Trade times require RFC 3339 with a UTC offset or Unix milliseconds")
    whole, fraction, zone = match.groups()
    delta = datetime.fromisoformat(whole + zone) - datetime(1970, 1, 1, tzinfo=UTC)
    return (delta.days * 86400 + delta.seconds) * 1_000_000_000 + int((fraction or "0").ljust(9, "0"))


def register(mcp: FastMCP) -> None:

    @mcp.tool()
    async def get_ticker(
        symbols: Annotated[str, Field(description="Comma-separated symbol codes, max 50. E.g. 'XAUUSD,BTCUSDT,AAPL.US'")],
        type: Annotated[str | None, Field(description="Product type for disambiguation when symbols share the same code across types. Values: stock, crypto, forex, indices, futures, options. E.g. type='indices' for '000001' = Shanghai Composite vs type='stock' for '000001' = Ping An Bank")] = None,
    ) -> dict:
        """Get real-time price snapshots for one or more symbols.

        Returns symbol, last_price and millisecond timestamp. Other fields are conditional,
        including open, prev_close, category, traded value and US extended-hours quotes.
        Crypto statistics use a rolling 24h window; traditional markets use the trading
        day/session. Supports stocks, forex/metals, indices, crypto, US options and US/CN/HK futures.
        Use full contract codes, e.g. NVDA270104C00132000 or ESH7. Option timestamp
        tracks the latest trade. US futures prev_close is the prior session settlement.
        """
        if type == "options":
            symbols = contract_codes(symbols)
        return await api.get("/v1/market/ticker", symbols=symbols, type=type)

    @mcp.tool()
    async def get_kline(
        symbol: Annotated[str, Field(description="Single symbol or full contract code, e.g. BTCUSDT, NVDA270104C00132000 or ESH7")],
        interval: Annotated[str, Field(description="Candle interval: 1m 3m 5m 15m 30m 1h 2h 4h 1d 1w 1M")],
        type: Annotated[str | None, Field(description="Product type for disambiguation: stock, crypto, forex, indices, futures, options")] = None,
        limit: Annotated[int | None, Field(description="Number of candles, default 100, max 1000")] = None,
        start_time: Annotated[int | None, Field(description="Start time as Unix milliseconds")] = None,
        end_time: Annotated[int | None, Field(description="End time as Unix milliseconds")] = None,
        adjust: Annotated[str | None, Field(description="Stock price adjustment: none (default), forward, backward; US/HK/CN stocks")] = None,
    ) -> dict:
        """Get historical OHLCV candles, including US options and US/CN/HK futures.

        The last candle may still be forming. Adjusted history may change after
        corporate actions; record query time and adjustment mode for backtests.
        Futures may include open_interest. US option volume counts contracts. Limit defaults to 100, caps at 1000;
        non-positive limits use 100. start_time must not exceed end_time.
        """
        if type == "options":
            symbol = contract_codes(symbol, maximum=1)
        return await api.get(
            "/v1/market/kline",
            symbol=symbol,
            interval=interval,
            type=type,
            limit=limit,
            start_time=start_time,
            end_time=end_time,
            adjust=adjust,
        )

    @mcp.tool()
    async def get_kline_latest(
        symbols: Annotated[str, Field(description="Comma-separated symbol codes, max 50. E.g. 'AAPL.US,TSLA.US'")],
        interval: Annotated[str, Field(description="Candle interval: 1m 3m 5m 15m 30m 1h 2h 4h 1d 1w 1M")],
        type: Annotated[str | None, Field(description="Product type for disambiguation: stock, crypto, forex, indices, futures, options")] = None,
        adjust: Annotated[str | None, Field(description="Stock price adjustment: none (default), forward, backward; US/HK/CN stocks")] = None,
    ) -> dict:
        """Get latest candles for symbols or full contracts (US options, US/CN/HK futures). The candle may be incomplete."""
        if type == "options":
            symbols = contract_codes(symbols)
        return await api.get("/v1/market/kline/latest", symbols=symbols, interval=interval, type=type, adjust=adjust)

    @mcp.tool()
    async def get_order_book(
        symbol: Annotated[str, Field(description=_CONTRACT_SYMBOL)],
        type: Annotated[str | None, Field(description="Product type for disambiguation: stock, crypto, forex, indices, futures, options")] = None,
    ) -> dict:
        """Get order book (market depth) with bid and ask price levels.

        Returns bids/asks as [price, quantity] arrays, best price first; timestamp in ms.
        Stock levels: US 1, HK 10, CN 5. Futures: US/CN 1, HK 10. US options:
        1 level and a string midpoint when available. Crypto: up to 1000 levels
        per side. Actual depth may be lower. There is no limit parameter.
        """
        if type == "options":
            symbol = contract_codes(symbol, maximum=1)
        return await api.get("/v1/market/depth", symbol=symbol, type=type)

    @mcp.tool()
    async def get_recent_trades(
        symbol: Annotated[str, Field(description=_CONTRACT_SYMBOL)],
        type: Annotated[str | None, Field(description="Product type for disambiguation: stock, crypto, forex, indices, futures, options")] = None,
        limit: Annotated[int | None, Field(ge=1, le=10000, description="Recent: default 100, max 1000. Historical: default 1000, max 10000.")] = None,
        date: Annotated[str | None, Field(pattern=r"^[0-9]{8}$", description="YYYYMMDD. Omit when specifying a time range.")] = None,
        start_time: Annotated[int | str | None, Field(description="Inclusive RFC 3339 time or Unix milliseconds. Requires end_time.")] = None,
        end_time: Annotated[int | str | None, Field(description="Inclusive RFC 3339 time or Unix milliseconds, later than start_time.")] = None,
    ) -> dict:
        """Get recent trades, or historical trades for US options and US/CN futures.

        Omit dates for recent trades. date means trade date for US options, session
        end date for US futures and trading day (including night session) for CN futures.
        Range limits: 365 calendar days apart for options and CN futures (Beijing
        dates for CN), 365 x 24 hours for US futures. History is ascending. Truncation
        keeps earliest options trades or latest futures trades. An empty list is valid.
        Read IDs as strings. Multiple trades can share a millisecond. CN futures
        history may have time_precision=second and side=unknown.
        """
        if date is not None and (start_time is not None or end_time is not None):
            raise ValueError("Use date or a time range, never both")
        if (start_time is None) != (end_time is None):
            raise ValueError("Provide start_time and end_time together")
        if date is not None:
            datetime.strptime(date, "%Y%m%d")
        if start_time is not None and end_time is not None:
            if _trade_time_ns(start_time) >= _trade_time_ns(end_time):
                raise ValueError("end_time must be later than start_time")
        if date is None and start_time is None:
            if limit is not None and limit > 1000:
                raise ValueError("Recent trades limit cannot exceed 1000")
        elif type is not None and type not in ("options", "futures"):
            raise ValueError("Historical trades support US options and US/CN futures")
        if type == "options":
            symbol = contract_codes(symbol, maximum=1)
        return await api.get(
            "/v1/market/trades", symbol=symbol, type=type, limit=limit,
            date=date, start_time=start_time, end_time=end_time,
        )

    @mcp.tool()
    async def get_available_symbols(
        type: Annotated[str | None, Field(description="Asset type: stock, crypto, forex, indices, futures, options")] = None,
        market: Annotated[str | None, Field(description="Market: GLOBAL, US, HK, CN")] = None,
        limit: Annotated[int | None, Field(ge=1, le=1000, description="Results per page, default 100, max 1000")] = None,
        offset: Annotated[int | None, Field(ge=0, description="Pagination offset")] = None,
        exchange: Annotated[Exchange | None, Field(description="US futures exchange: CME, CBOT, NYMEX, COMEX.")] = None,
        category: Annotated[Category | None, Field(description="US futures category: energy, freight, equity, metals, agricultural, weather, commodity_index, foreign_exchange, interest_rate, housing.")] = None,
    ) -> dict:
        """Query supported trading symbols. Follow data.pagination.total.

        market=US, type=options returns underlyings like NVDA. Pass one to
        get_option_contracts or get_option_chain. For US futures use market=US,
        type=futures, e.g. exchange=CME and category=equity. Use the returned
        contract code directly. CN and HK futures are also supported.
        """
        if exchange is not None or category is not None:
            if (type is not None and type != "futures") or (market is not None and market.upper() != "US"):
                raise ValueError("exchange and category filter US futures only")
        return await api.get(
            "/v1/symbols/available", type=type, market=market, limit=limit,
            offset=offset, exchange=exchange, category=category,
        )

    @mcp.tool()
    async def get_ex_factors(
        symbols: Annotated[str, Field(description="Comma-separated US/HK/CN stock symbols")],
        type: Annotated[str | None, Field(description="Only stock; omit for unambiguous symbols")] = None,
        start_time: Annotated[int | None, Field(description="Inclusive start time, Unix milliseconds")] = None,
        end_time: Annotated[int | None, Field(description="Inclusive end time, Unix milliseconds")] = None,
    ) -> dict:
        """Get stock adjustment factors at data.data.{symbol} in the response envelope.

        Each event has forward/backward factors: adjusted = raw * factor_a + factor_b.
        Forward: apply factors after the candle timestamp oldest first. Backward:
        apply factors at/before the timestamp newest first. For ordinary adjusted
        candles, use get_kline or get_kline_latest with adjust instead.
        """
        return await api.get(
            "/v1/market/kline/ex-factors",
            symbols=symbols, type=type, start_time=start_time, end_time=end_time,
        )
